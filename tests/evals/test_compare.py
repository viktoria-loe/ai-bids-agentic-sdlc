"""Compare evaluation runs made entirely with the synthetic fixture."""

import csv
import json
from dataclasses import replace
from pathlib import Path

import pytest

from bids.assess.config import Caps, Price, RuleFilterSettings, Settings
from bids.assess.fake import DEFAULT_ANSWER, FakeAssessor
from bids.cli import main
from bids.dataset.load import load_records
from bids.dataset.record import TenderRecord
from bids.evals.runner import run_eval

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "notices.jsonl"
SETTINGS = Settings(
    caps=Caps(max_notices=200, max_cost_gbp=2),
    rule_filter=RuleFilterSettings(cpv_prefixes=("72", "48"), team_words=("AI",)),
    prices={"test": Price(1, 5)},
    sample_turned_down=1,
)


def make_run(
    root: Path,
    set_path: Path,
    name: str,
    answers: dict[str, str] | None = None,
    *,
    repeats: int = 3,
    caps: Caps = SETTINGS.caps,
    records: list[TenderRecord] | None = None,
) -> Path:
    fake = FakeAssessor(
        answers={
            notice_id: json.dumps({**json.loads(DEFAULT_ANSWER), "verdict": verdict, "score": 50})
            for notice_id, verdict in (answers or {}).items()
        }
    )
    return run_eval(
        records if records is not None else load_records(set_path),
        fake,
        set_path=set_path,
        repeats=repeats,
        caps=caps,
        rule_filter=SETTINGS.rule_filter,
        sample_turned_down=SETTINGS.sample_turned_down,
        price=Price(1, 5),
        runs_dir=root,
        run_id=name,
        deployment="test",
        commit="synthetic",
    )


def sampled_ids(run_dir: Path) -> list[str]:
    with (run_dir / "repeat-1" / "to-label.csv").open(encoding="utf-8-sig", newline="") as file:
        return [row["id"] for row in csv.DictReader(file) if row["sample"] == "yes"]


@pytest.fixture
def dataset(tmp_path: Path) -> Path:
    path = tmp_path / "dev.jsonl"
    path.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    return path


def compare(a: Path, b: Path) -> int:
    return main(["eval", "--compare", str(a), str(b)], settings=SETTINGS)


def test_comparison_uses_current_labels_and_only_prints_safe_details(
    tmp_path: Path, dataset: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a = make_run(tmp_path, dataset, "a")
    rows = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines()]
    rows[0]["label"] = "Maybe"
    dataset.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    b = make_run(tmp_path, dataset, "b", {"fixture-002": "No"})
    before = {p: p.read_bytes() for run in (a, b) for p in run.rglob("*") if p.is_file()}

    assert compare(a, b) == 0
    out = capsys.readouterr().out
    for text in ("Recall on Yes", "Yes to wrong asks", "Agreement", "Stability", "Cost per week"):
        assert text in out
    assert "fixture-002" in out
    assert "Yes Yes Yes -> No No No" in out
    assert "fixture-001" not in out
    assert "Case management" not in out
    assert "synthetic" not in out
    output = b / "compare-a.md"
    assert str(output) in out
    contents = output.read_text(encoding="utf-8")
    assert "Case management software" in contents
    assert "Maybe" in contents
    assert all(p.read_bytes() == data for p, data in before.items())
    assert set(p for run in (a, b) for p in run.rglob("*") if p.is_file()) == {*before, output}


def test_no_finished_repeat_names_the_run(
    tmp_path: Path, dataset: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a = make_run(tmp_path, dataset, "unfinished", caps=Caps(1, 2))
    b = make_run(tmp_path, dataset, "finished")
    assert compare(a, b) == 1
    assert "unfinished" in capsys.readouterr().err
    assert not (b / "compare-unfinished.md").exists()


def test_eval_run_ids_seed_distinct_samples_on_the_synthetic_fixture(
    tmp_path: Path, dataset: Path
) -> None:
    fixture_records = load_records(dataset)
    dropped_record = fixture_records[2]
    records = [replace(dropped_record, id=f"fixture-sample-{number:02}") for number in range(30)]

    first = make_run(tmp_path, dataset, "first-eval", repeats=1, records=records)
    second = make_run(tmp_path, dataset, "second-eval", repeats=1, records=records)

    assert len(sampled_ids(first)) == 1
    assert len(sampled_ids(second)) == 1
    assert sampled_ids(first) != sampled_ids(second)


@pytest.mark.parametrize("different_set", [True, False])
def test_different_sets_or_notices_are_rejected(
    tmp_path: Path, dataset: Path, capsys: pytest.CaptureFixture[str], different_set: bool
) -> None:
    a = make_run(tmp_path, dataset, "a")
    other = tmp_path / "other.jsonl"
    other.write_text(dataset.read_text(encoding="utf-8"), encoding="utf-8")
    b = make_run(tmp_path, other if different_set else dataset, "b")
    if not different_set:
        metadata_path = b / "eval.json"
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        metadata["notice_ids"].pop()
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    assert compare(a, b) == 1
    err = capsys.readouterr().err
    assert str(dataset) in err
    assert str(other if different_set else dataset) in err
    assert "6" in err
    assert ("6" if different_set else "5") in err
    assert not (b / "compare-a.md").exists()


def test_completed_repeats_are_used_not_unfinished_ones(
    tmp_path: Path, dataset: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a = make_run(tmp_path, dataset, "a", caps=Caps(7, 2))
    b = make_run(tmp_path, dataset, "b")
    assert compare(a, b) == 0
    assert "not measured" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("answers", "outcome"),
    [
        ({}, "Not better"),
        ({"fixture-002": "Maybe", "fixture-005": "No"}, "Better"),
        ({"fixture-001": "No", "fixture-004": "No"}, "Mixed: a quality measure got worse"),
    ],
)
def test_better_rule(
    tmp_path: Path,
    dataset: Path,
    capsys: pytest.CaptureFixture[str],
    answers: dict[str, str],
    outcome: str,
) -> None:
    a = make_run(tmp_path, dataset, "a")
    b = make_run(tmp_path, dataset, "b", answers)
    assert compare(a, b) == 0
    assert outcome in capsys.readouterr().out


@pytest.mark.parametrize(
    ("cost", "answer", "expected"),
    [
        (0.01, {"fixture-002": "Maybe"}, "Not better"),
        (0.005, {}, "Better (Cost per week)"),
        (1.0, {"fixture-002": "Maybe", "fixture-005": "No"}, "Not better (Cost per week)"),
    ],
)
def test_cost_and_one_notice_threshold(
    tmp_path: Path,
    dataset: Path,
    capsys: pytest.CaptureFixture[str],
    cost: float,
    answer: dict[str, str],
    expected: str,
) -> None:
    a = make_run(tmp_path, dataset, "a")
    b = make_run(tmp_path, dataset, "b", answer)
    path = b / "eval.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    meta["repeat_costs"] = [cost] * 3
    path.write_text(json.dumps(meta), encoding="utf-8")
    assert compare(a, b) == 0
    assert expected in capsys.readouterr().out


def test_wrong_ask_increase_is_worse(
    tmp_path: Path, dataset: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines()]
    for row in rows[:2]:
        row["label"] = "No"
        row["label_group"] = "wrong-ask"
    dataset.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    a = make_run(tmp_path, dataset, "a", {"fixture-001": "No", "fixture-002": "No"})
    b = make_run(tmp_path, dataset, "b")
    assert compare(a, b) == 0
    assert "Mixed: a quality measure got worse (Yes to wrong asks)" in capsys.readouterr().out


def test_same_verdicts_with_new_labels_are_not_a_change(
    tmp_path: Path, dataset: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a = make_run(tmp_path, dataset, "a")
    rows = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines()]
    rows[-1]["label"] = "No"
    dataset.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    b = make_run(tmp_path, dataset, "b")
    assert compare(a, b) == 0
    out = capsys.readouterr().out
    assert "Changed verdicts: 0 notices" in out
    assert "| Agreement | 50.0% | 50.0% | +0.0% | 6 | 6 |" in out
