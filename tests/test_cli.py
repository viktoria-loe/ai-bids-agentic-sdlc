"""`bids assess` end to end on the synthetic fixture, with the fake assessor (#30)."""

import csv
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import NoReturn

import pytest

from bids.assess.assessor import Assessor
from bids.assess.config import Caps, Price, RuleFilterSettings, Settings
from bids.assess.fake import FakeAssessor
from bids.cli import main

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "notices.jsonl"
SETTINGS = Settings(
    caps=Caps(max_notices=200, max_cost_gbp=2.0),
    rule_filter=RuleFilterSettings(cpv_prefixes=("72", "48"), team_words=("AI",)),
    prices={"test-deployment": Price(1.0, 5.0)},
)


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BIDS_MODEL_DEPLOYMENT", "test-deployment")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "profile.md").write_text(
        "A team that builds AI software.", encoding="utf-8"
    )
    return tmp_path


def fake_factory(fake: FakeAssessor) -> Callable[[str], Assessor]:
    def make(profile: str) -> Assessor:
        assert profile == "A team that builds AI software."
        return fake

    return make


@pytest.mark.parametrize("name", ["../outside", "/outside", "split", "weeks/../golden"])
def test_set_check_refuses_invalid_names(
    workdir: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    assert main(["set", "check", name]) == 1
    assert "set" in capsys.readouterr().err


def test_set_check_missing_named_set_refuses(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["set", "check", "absent"]) == 1
    assert "absent" in capsys.readouterr().err


def test_eval_requires_judge_deployment_or_opt_out(
    workdir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("BIDS_JUDGE_DEPLOYMENT", raising=False)
    (workdir / "data" / "dev.jsonl").write_text(
        FIXTURE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    fake = FakeAssessor()

    assert (
        main(["eval", "--set", "dev"], assessor_factory=fake_factory(fake), settings=SETTINGS) == 1
    )
    error = capsys.readouterr().err
    assert "BIDS_JUDGE_DEPLOYMENT" in error
    assert "--no-judge" in error
    assert fake.calls == []


@pytest.mark.parametrize(
    ("judge_deployment", "expected"),
    [("test-deployment", "must differ"), ("unpriced-judge", "no price")],
)
def test_eval_refuses_invalid_judge_deployments(
    workdir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    judge_deployment: str,
    expected: str,
) -> None:
    monkeypatch.setenv("BIDS_JUDGE_DEPLOYMENT", judge_deployment)
    (workdir / "data" / "dev.jsonl").write_text(
        FIXTURE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    fake = FakeAssessor()
    assert (
        main(["eval", "--set", "dev"], assessor_factory=fake_factory(fake), settings=SETTINGS) == 1
    )
    assert expected in capsys.readouterr().err
    assert fake.calls == []


def test_eval_no_judge_skips_deployment_and_judge(
    workdir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("BIDS_JUDGE_DEPLOYMENT", raising=False)
    (workdir / "data" / "dev.jsonl").write_text(
        FIXTURE.read_text(encoding="utf-8"), encoding="utf-8"
    )

    def no_judge(deployment: str) -> NoReturn:
        raise AssertionError(f"unexpected judge {deployment}")

    assert (
        main(
            ["eval", "--set", "dev", "--no-judge", "--repeats", "1"],
            assessor_factory=fake_factory(FakeAssessor()),
            settings=SETTINGS,
            judge_factory=no_judge,
        )
        == 0
    )
    (run_dir,) = run_dirs(workdir)
    assert not (run_dir / "judge.jsonl").exists()


def run_dirs(workdir: Path) -> list[Path]:
    return sorted((workdir / "runs").iterdir())


def test_fetch_rejects_a_non_monday_before_contacting_the_client(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["fetch", "--week", "2026-06-02"])

    assert code == 1
    output = capsys.readouterr()
    assert not output.out
    assert len(output.err.splitlines()) == 1
    assert "Monday" in output.err


def test_fetch_selectors_are_required_and_mutually_exclusive() -> None:
    for args in (
        ["fetch"],
        ["fetch", "--notice"],
        ["fetch", "--week", "2026-03-23", "--notice", "000001-2026"],
    ):
        with pytest.raises(SystemExit) as error:
            main(args)
        assert error.value.code == 2


def test_assess_accepts_a_fetched_notice(workdir: Path) -> None:
    from bids.sources.find_a_tender import FindATenderClient
    from bids.sources.http import Response

    class Http:
        def get(self, url: str) -> Response:
            package = {
                "releases": [
                    {
                        "id": "000001-2026",
                        "ocid": "synthetic-1",
                        "date": "2026-03-23T12:00:00Z",
                        "tender": {
                            "title": "Synthetic AI opportunity",
                            "documents": [{"id": "000001-2026", "noticeType": "UK4"}],
                        },
                    }
                ]
            }
            return Response(200, {}, json.dumps(package).encode())

    assert main(["fetch", "--notice", "000001-2026"], fetch_client=FindATenderClient(Http())) == 0
    fake = FakeAssessor()
    assert (
        main(
            ["assess", str(workdir / "data/notices/000001-2026.jsonl")],
            assessor_factory=fake_factory(fake),
            settings=SETTINGS,
        )
        == 0
    )
    assert len(fake.calls) == 1


def test_bids_assess_runs_the_fixture_end_to_end(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeAssessor()

    code = main(["assess", str(FIXTURE)], assessor_factory=fake_factory(fake), settings=SETTINGS)

    assert code == 0
    (run_dir,) = run_dirs(workdir)
    lines = [
        json.loads(line)
        for line in (run_dir / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [line["id"] for line in lines] == [f"fixture-00{n}" for n in range(1, 7)]
    assert lines[2] == {
        "id": "fixture-003",
        "verdict": "No",
        "score": 0,
        "reasons": ["rule filter"],
    }
    assert len(fake.calls) == 5
    out = capsys.readouterr().out
    assert run_dir.name in out
    assert "6 read, 5 kept by the rule filter, 5 assessed, 0 errors" in out


def test_assess_uses_the_sample_size_from_settings(
    workdir: Path,
) -> None:
    settings = replace(SETTINGS, sample_turned_down=0)
    assert (
        main(
            ["assess", str(FIXTURE)],
            assessor_factory=fake_factory(FakeAssessor()),
            settings=settings,
        )
        == 0
    )

    (run_dir,) = run_dirs(workdir)
    with (run_dir / "to-label.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert all(not row["sample"] for row in rows)


def test_the_console_never_prints_tender_text(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeAssessor(answers={"fixture-001": "not json"})

    main(["assess", str(FIXTURE)], assessor_factory=fake_factory(fake), settings=SETTINGS)

    out = capsys.readouterr()
    for text in ("planning", "Example County Council", "Fake: fits", "Library roof"):
        assert text not in out.out + out.err


def test_a_cap_from_the_command_line_stops_the_run(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeAssessor()

    code = main(
        ["assess", str(FIXTURE), "--max-notices", "2"],
        assessor_factory=fake_factory(fake),
        settings=SETTINGS,
    )

    assert code == 0
    assert len(fake.calls) == 2
    assert "Stopped by --max-notices (2)" in capsys.readouterr().out


def test_a_missing_profile_fails_with_one_line(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workdir / "data" / "profile.md").unlink()

    code = main(
        ["assess", str(FIXTURE)], assessor_factory=fake_factory(FakeAssessor()), settings=SETTINGS
    )

    assert code == 1
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1
    assert "data/profile.md" in err[0]


def test_an_unpriced_deployment_fails_before_any_call(
    workdir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BIDS_MODEL_DEPLOYMENT", "unpriced")
    fake = FakeAssessor()

    code = main(["assess", str(FIXTURE)], assessor_factory=fake_factory(fake), settings=SETTINGS)

    assert code == 1
    assert fake.calls == []
    assert 'no price for deployment "unpriced"' in capsys.readouterr().err


def test_a_bad_set_file_fails_with_its_file_and_line(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = workdir / "bad.jsonl"
    bad.write_text('{"source": "fixture", "title": "No id"}\n', encoding="utf-8")

    code = main(
        ["assess", str(bad)], assessor_factory=fake_factory(FakeAssessor()), settings=SETTINGS
    )

    assert code == 1
    assert f'{bad}:1: missing "id"' in capsys.readouterr().err


def test_eval_runs_three_repeats_and_reports_the_fixture(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workdir / "data" / "dev.jsonl").write_text(
        FIXTURE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    fake = FakeAssessor(answers={"fixture-002": "bad output"})

    assert (
        main(
            ["eval", "--no-judge", "--set", "dev"],
            assessor_factory=fake_factory(fake),
            settings=SETTINGS,
        )
        == 0
    )

    (run_dir,) = run_dirs(workdir)
    assert len(fake.calls) == 15
    for repeat in range(1, 4):
        label_file = run_dir / f"repeat-{repeat}" / "to-label.csv"
        assert label_file.read_bytes().startswith(b"\xef\xbb\xbf")
        with label_file.open(encoding="utf-8-sig", newline="") as file:
            label_rows = list(csv.DictReader(file))
        assert [row["id"] for row in label_rows] == [f"fixture-00{n}" for n in range(1, 7)]
        assert label_rows[1]["verdict"] == "error"
        assert label_rows[2]["reasons"] == "rule filter"
        assert (
            len(
                (run_dir / f"repeat-{repeat}" / "verdicts.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
            )
            == 6
        )
    report = (run_dir / "report.md").read_text(encoding="utf-8")
    for text in (
        "Recall on Yes",
        "Yes to wrong asks",
        "Agreement",
        "Stability",
        "Cost per week",
        "90%",
        "20%",
        "80%",
        "£5",
        "3 errors",
        "Case management software",
        "Maybe",
        "model output did not fit",
    ):
        assert text in report
    assert "Case management software" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("cap", "value", "calls", "finished"),
    [
        ("--max-notices", "7", 7, 1),
        ("--max-cost", "0.013", 7, 1),
        ("--max-notices", "2", 2, 0),
    ],
)
def test_eval_caps_apply_across_repeats(
    workdir: Path,
    capsys: pytest.CaptureFixture[str],
    cap: str,
    value: str,
    calls: int,
    finished: int,
) -> None:
    (workdir / "data" / "dev.jsonl").write_text(
        FIXTURE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    fake = FakeAssessor()

    assert (
        main(
            ["eval", "--no-judge", "--set", "dev", cap, value],
            assessor_factory=fake_factory(fake),
            settings=SETTINGS,
        )
        == 0
    )

    (run_dir,) = run_dirs(workdir)
    report = (run_dir / "report.md").read_text(encoding="utf-8")
    assert len(fake.calls) == calls
    assert cap in capsys.readouterr().out
    assert cap in report
    assert f"repeat {finished + 1}" in report
    assert "not measured" in report
    assert ("not scored" in report.lower()) == (finished == 0)
    if not finished:
        assert "Not scored: no repeat finished." in report


def test_eval_rescore_reads_new_labels_without_assessor(
    workdir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dataset = workdir / "data" / "dev.jsonl"
    dataset.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    fake = FakeAssessor()
    assert (
        main(
            ["eval", "--no-judge", "--set", "dev"],
            assessor_factory=fake_factory(fake),
            settings=SETTINGS,
        )
        == 0
    )
    (run_dir,) = run_dirs(workdir)
    before = (run_dir / "report.md").read_text(encoding="utf-8")
    rows = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines()]
    rows[-1]["label"] = "No"
    dataset.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    monkeypatch.delenv("BIDS_MODEL_DEPLOYMENT")

    def no_assessor(_profile: str) -> Assessor:
        raise AssertionError("rescoring must not create an assessor")

    assert (
        main(["eval", "--score", str(run_dir)], assessor_factory=no_assessor, settings=SETTINGS)
        == 0
    )
    after = (run_dir / "report.md").read_text(encoding="utf-8")
    assert len(fake.calls) == 15
    assert "Website accessibility" not in before
    assert "Website accessibility" in after


def test_eval_rescore_uses_imported_labels(workdir: Path) -> None:
    dataset = workdir / "data" / "dev.jsonl"
    dataset.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    assert (
        main(
            ["eval", "--no-judge", "--set", "dev", "--repeats", "1"],
            assessor_factory=fake_factory(FakeAssessor()),
            settings=SETTINGS,
        )
        == 0
    )
    (run_dir,) = run_dirs(workdir)
    csv_path = run_dir / "repeat-1" / "to-label.csv"
    with csv_path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        fields = reader.fieldnames
        rows = list(reader)
    assert fields is not None
    rows[-1]["label"] = "No"
    rows[-1]["labeller"] = "fixture"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    assert main(["label", "import", str(csv_path), "--from", str(dataset), "--set", "dev"]) == 0
    assert main(["eval", "--score", str(run_dir)], settings=SETTINGS) == 0
    assert "Website accessibility" in (run_dir / "report.md").read_text(encoding="utf-8")


def test_eval_weeks_set_reports_actual_cost_per_repeat(workdir: Path) -> None:
    weeks = workdir / "data" / "weeks"
    weeks.mkdir()
    (weeks / "2026-11-30.jsonl").write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    fake = FakeAssessor()

    assert (
        main(
            ["eval", "--no-judge", "--set", "weeks/2026-11-30"],
            assessor_factory=fake_factory(fake),
            settings=SETTINGS,
        )
        == 0
    )
    (run_dir,) = run_dirs(workdir)
    assert len(fake.calls) == 15
    report = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "Cost per week: £0.0100" in report
    assert main(["eval", "--score", str(run_dir)], settings=SETTINGS) == 0
    assert "Cost per week: £0.0100" in (run_dir / "report.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "name",
    [
        "../dev",
        "other/2026-11-30",
        "weeks/../dev",
        "weeks/2026-02-30",
        "weeks/20261130",
        "weeks/2026-11-30/extra",
        "/weeks/2026-11-30",
        r"weeks\2026-11-30",
    ],
)
def test_eval_rejects_invalid_set_paths(
    workdir: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    fake = FakeAssessor()
    assert (
        main(
            ["eval", "--no-judge", "--set", name],
            assessor_factory=fake_factory(fake),
            settings=SETTINGS,
        )
        == 1
    )
    assert "set must" in capsys.readouterr().err
    assert fake.calls == []


def test_a_missing_set_file_fails_with_one_line_before_any_call(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = workdir / "missing.jsonl"
    fake = FakeAssessor()

    code = main(["assess", str(missing)], assessor_factory=fake_factory(fake), settings=SETTINGS)

    assert code == 1
    captured = capsys.readouterr()
    lines = captured.err.splitlines()
    assert len(lines) == 1
    assert missing.name in lines[0]
    assert "Traceback" not in captured.err
    assert fake.calls == []


@pytest.mark.parametrize("reason", [None, "", "  \t"])
def test_holdout_requires_a_nonblank_final_reason_before_any_call(
    workdir: Path, capsys: pytest.CaptureFixture[str], reason: str | None
) -> None:
    fake = FakeAssessor()
    args = ["eval", "--no-judge", "--set", "holdout"]
    if reason is not None:
        args += ["--final", reason]

    assert main(args, assessor_factory=fake_factory(fake), settings=SETTINGS) == 1
    assert "--final" in capsys.readouterr().err
    assert fake.calls == []
    assert not (workdir / "runs").exists()


@pytest.mark.parametrize("name", ["dev", "weeks/2026-11-30"])
def test_final_is_refused_for_other_sets_before_any_call(
    workdir: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    fake = FakeAssessor()
    assert (
        main(
            ["eval", "--no-judge", "--set", name, "--final", "final check"],
            assessor_factory=fake_factory(fake),
            settings=SETTINGS,
        )
        == 1
    )
    assert "only" in capsys.readouterr().err and fake.calls == []
    assert not (workdir / "runs").exists()


def test_holdout_use_is_logged_before_calls_and_rescoring_does_not_log(
    workdir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (workdir / "data" / "holdout.jsonl").write_text(
        FIXTURE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    (workdir / "data" / "dev.jsonl").write_text(
        FIXTURE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    runs = workdir / "custom-runs"
    log = runs / "holdout-log.jsonl"
    monkeypatch.setattr("bids.cli._commit", lambda: "abc123")
    fake = FakeAssessor()

    def checked_factory(profile: str) -> Assessor:
        assert profile
        assert not log.exists()
        return fake

    assert (
        main(
            [
                "eval",
                "--no-judge",
                "--set",
                "holdout",
                "--final",
                "final check",
                "--runs-dir",
                str(runs),
            ],
            assessor_factory=checked_factory,
            settings=SETTINGS,
        )
        == 0
    )
    (entry,) = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    run_dir = runs / entry["run_id"]
    assert entry["commit"] == "abc123"
    assert entry["reason"] == "final check"
    assert date.fromisoformat(entry["date"])
    assert "Hold-out uses: 1" in (run_dir / "report.md").read_text(encoding="utf-8")

    assert (
        main(
            ["eval", "--no-judge", "--set", "dev", "--runs-dir", str(runs), "--repeats", "1"],
            assessor_factory=fake_factory(FakeAssessor()),
            settings=SETTINGS,
        )
        == 0
    )
    dev_dir = next(path for path in runs.iterdir() if path.is_dir() and path != run_dir)
    assert "Hold-out uses: 1" in (dev_dir / "report.md").read_text(encoding="utf-8")
    before = log.read_text(encoding="utf-8")
    monkeypatch.delenv("BIDS_MODEL_DEPLOYMENT")
    assert main(["eval", "--score", str(run_dir)], settings=SETTINGS) == 0
    assert log.read_text(encoding="utf-8") == before
    assert "Hold-out uses: 1" in (run_dir / "report.md").read_text(encoding="utf-8")


def test_holdout_failed_run_is_logged_before_assessment(
    workdir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (workdir / "data" / "holdout.jsonl").write_text(
        FIXTURE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    log = workdir / "runs" / "holdout-log.jsonl"

    def fail(*args: object, **kwargs: object) -> None:
        assert (
            json.loads(log.read_text(encoding="utf-8").splitlines()[0])["reason"] == "failure check"
        )
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr("bids.evals.runner.run_assess", fail)
    assert (
        main(
            ["eval", "--no-judge", "--set", "holdout", "--final", "failure check"],
            assessor_factory=fake_factory(FakeAssessor()),
            settings=SETTINGS,
        )
        == 1
    )
    assert len(log.read_text(encoding="utf-8").splitlines()) == 1


def test_report_counts_no_log_and_a_capped_holdout_use(workdir: Path) -> None:
    for name in ("dev", "holdout"):
        (workdir / "data" / f"{name}.jsonl").write_text(
            FIXTURE.read_text(encoding="utf-8"), encoding="utf-8"
        )
    assert (
        main(
            ["eval", "--no-judge", "--set", "dev", "--repeats", "1"],
            assessor_factory=fake_factory(FakeAssessor()),
            settings=SETTINGS,
        )
        == 0
    )
    (dev_dir,) = run_dirs(workdir)
    assert "Hold-out uses: 0" in (dev_dir / "report.md").read_text(encoding="utf-8")
    assert (
        main(
            ["eval", "--no-judge", "--set", "holdout", "--final", "capped", "--max-notices", "0"],
            assessor_factory=fake_factory(FakeAssessor()),
            settings=SETTINGS,
        )
        == 0
    )
    log = workdir / "runs" / "holdout-log.jsonl"
    assert len(log.read_text(encoding="utf-8").splitlines()) == 1
    run_dir = workdir / "runs" / json.loads(log.read_text(encoding="utf-8"))["run_id"]
    assert "Hold-out uses: 1" in (run_dir / "report.md").read_text(encoding="utf-8")
    assert (
        main(
            [
                "eval",
                "--no-judge",
                "--set",
                "holdout",
                "--final",
                "second\ncheck",
                "--max-notices",
                "0",
            ],
            assessor_factory=fake_factory(FakeAssessor()),
            settings=SETTINGS,
        )
        == 0
    )
    entries = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert len(entries) == 2
    assert entries[1]["reason"] == "second\ncheck"
    assert entries[0]["run_id"] != entries[1]["run_id"]
    assert main(["eval", "--score", str(dev_dir)], settings=SETTINGS) == 0
    assert "Hold-out uses: 2" in (dev_dir / "report.md").read_text(encoding="utf-8")


def test_unwritable_holdout_log_stops_before_assessment(workdir: Path) -> None:
    (workdir / "data" / "holdout.jsonl").write_text(
        FIXTURE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    (workdir / "runs" / "holdout-log.jsonl").mkdir(parents=True)
    fake = FakeAssessor()

    assert (
        main(
            ["eval", "--no-judge", "--set", "holdout", "--final", "final check"],
            assessor_factory=fake_factory(fake),
            settings=SETTINGS,
        )
        == 1
    )
    assert fake.calls == []
