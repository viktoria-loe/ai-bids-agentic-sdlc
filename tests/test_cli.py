"""`bids assess` end to end on the synthetic fixture, with the fake assessor (#30)."""

import json
from collections.abc import Callable
from pathlib import Path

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


def run_dirs(workdir: Path) -> list[Path]:
    return sorted((workdir / "runs").iterdir())


def test_bids_assess_runs_the_fixture_end_to_end(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeAssessor()

    code = main(["assess", str(FIXTURE)], assessor_factory=fake_factory(fake), settings=SETTINGS)

    assert code == 0
    (run_dir,) = run_dirs(workdir)
    lines = [json.loads(line) for line in (run_dir / "verdicts.jsonl").read_text().splitlines()]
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
