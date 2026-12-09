import json
from dataclasses import replace
from pathlib import Path

import pytest

from bids.cli import main
from bids.dataset.load import load_records, write_records
from bids.dataset.record import Label, LabelGroup, TenderRecord


def record(id: str, *, label: Label = "Yes", group: LabelGroup | None = "bid-on") -> TenderRecord:
    return TenderRecord(id=id, source="synthetic", title="Example", label=label, label_group=group)


def assignments(path: Path) -> dict[str, dict[str, str]]:
    return {row["id"]: row for line in path.read_text().splitlines() if (row := json.loads(line))}


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "data"
    path.mkdir()
    return path


def test_split_is_repeatable_and_addition_does_not_move_existing_ids(data: Path) -> None:
    records = [record(f"id-{n}") for n in range(6)]
    write_records(data / "golden.jsonl", records)
    assert main(["set", "split"]) == 0
    paths = [data / f"{name}.jsonl" for name in ("split", "dev", "holdout")]
    before = [path.read_bytes() for path in paths]
    original = assignments(paths[0])
    assert main(["set", "split"]) == 0
    assert [path.read_bytes() for path in paths] == before
    write_records(data / "golden.jsonl", [*records, record("id-new")])
    assert main(["set", "split"]) == 0
    after = assignments(paths[0])
    assert all(after[id] == assignment for id, assignment in original.items())
    assert len(after) == 7


def test_scanned_goes_to_dev_and_other_new_ids_level_stratum(data: Path) -> None:
    scanned = [record("s1"), record("s2"), record("s3")]
    write_records(data / "golden.jsonl", scanned)
    write_records(data / "scanned.jsonl", scanned)
    assert main(["set", "split"]) == 0
    assert all(row["part"] == "dev" for row in assignments(data / "split.jsonl").values())
    new = record("s4")
    write_records(data / "scanned.jsonl", [*scanned, new])
    write_records(data / "golden.jsonl", [*scanned, new, record("n1"), record("n2")])
    assert main(["set", "split"]) == 0
    result = assignments(data / "split.jsonl")
    assert result["s4"]["part"] == "dev"
    assert result["n1"]["part"] == result["n2"]["part"] == "holdout"


def test_scanned_holdout_conflict_refuses_without_writing(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    records = [record("a"), record("b")]
    write_records(data / "golden.jsonl", records)
    assert main(["set", "split"]) == 0
    selected = next(
        id for id, row in assignments(data / "split.jsonl").items() if row["part"] == "holdout"
    )
    write_records(data / "scanned.jsonl", [record(selected)])
    paths = list(data.glob("*.jsonl"))
    before = {path: path.read_bytes() for path in paths}
    assert main(["set", "split"]) == 1
    assert selected in capsys.readouterr().err
    assert {path: path.read_bytes() for path in paths} == before


def test_relabel_and_removal_preserve_assignments_and_refresh_sets(data: Path) -> None:
    records = [record("a"), record("b")]
    write_records(data / "golden.jsonl", records)
    assert main(["set", "split"]) == 0
    original = assignments(data / "split.jsonl")
    changed = replace(records[0], label="No", label_group=None)
    write_records(data / "golden.jsonl", [changed])
    assert main(["set", "split"]) == 0
    assert assignments(data / "split.jsonl") == original
    assert load_records(data / f"{original['a']['part']}.jsonl") == [changed]
    assert not load_records(data / f"{original['b']['part']}.jsonl")


def test_unlabelled_ids_refused_without_writes(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_records(data / "golden.jsonl", [replace(record("unlabelled"), label=None)])
    before = {path: path.read_bytes() for path in data.iterdir()}
    assert main(["set", "split"]) == 1
    assert "unlabelled" in capsys.readouterr().err
    assert {path: path.read_bytes() for path in data.iterdir()} == before


def test_separate_strata_and_counts_only(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_records(
        data / "golden.jsonl", [record("a"), record("b"), record("c", label="No", group=None)]
    )
    assert main(["set", "split"]) == 0
    result = assignments(data / "split.jsonl")
    assert result["a"]["part"] != result["b"]["part"]
    output = capsys.readouterr().out
    assert "Yes" in output and "No" in output and "new" in output
    assert "Example" not in output


def test_traps_and_missing_golden_and_scanned(data: Path) -> None:
    write_records(data / "traps.jsonl", [record("trap", label="No", group="wrong-ask")])
    assert main(["set", "split"]) == 0
    result = assignments(data / "split.jsonl")
    assert [r.id for r in load_records(data / f"{result['trap']['part']}.jsonl")] == ["trap"]


def test_invalid_assignment_refused_without_writes(data: Path) -> None:
    write_records(data / "golden.jsonl", [record("a")])
    (data / "split.jsonl").write_text('{"id":"a","part":"bad","assigned_on":"2026-01-01"}\n')
    before = {path: path.read_bytes() for path in data.iterdir()}
    assert main(["set", "split"]) == 1
    assert {path: path.read_bytes() for path in data.iterdir()} == before


def test_stale_malformed_outputs_are_replaced(data: Path) -> None:
    write_records(data / "golden.jsonl", [record("a")])
    (data / "dev.jsonl").write_text("stale output\n")
    (data / "holdout.jsonl").write_text("stale output\n")
    assert main(["set", "split"]) == 0
    assert sum(len(load_records(data / f"{part}.jsonl")) for part in ("dev", "holdout")) == 1
