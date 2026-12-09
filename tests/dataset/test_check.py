from dataclasses import replace
from pathlib import Path

import pytest

from bids.cli import main
from bids.dataset.load import load_records, write_records
from bids.dataset.record import Label, LabelGroup, TenderRecord


def record(
    id: str, *, label: Label | None = "Yes", group: LabelGroup | None = "bid-on"
) -> TenderRecord:
    return TenderRecord(
        id=id,
        source="synthetic",
        title="PRIVATE TITLE",
        description="PRIVATE DESCRIPTION",
        label=label,
        label_group=group,
        label_reason="PRIVATE REASON",
    )


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "data"
    path.mkdir()
    write_records(path / "golden.jsonl", [record("yes"), record("other")])
    write_records(path / "traps.jsonl", [record("trap", label="No", group="wrong-ask")])
    assert main(["set", "split"]) == 0
    return path


def test_default_checks_all_four_sets_without_writing(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in data.iterdir()}
    assert main(["set", "check"]) == 0
    output = capsys.readouterr()
    assert not output.err
    for name in ("golden", "traps", "dev", "holdout"):
        assert f"{name}:" in output.out
    assert "PRIVATE" not in output.out
    assert {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in data.iterdir()} == before


def test_named_set_checks_only_its_rules_and_prints_exact_counts(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_records(
        data / "scanned.jsonl",
        [
            record("a"),
            record("b", label="Maybe", group=None),
            record("c", label="No", group="no-bid"),
            record("d", label="Fit but not bid", group="no-bid"),
            record("e", label="No", group="wrong-ask"),
            record("f", label=None, group=None),
        ],
    )
    (data / "dev.jsonl").write_text("unrelated broken set\n")
    capsys.readouterr()
    assert main(["set", "check", "scanned"]) == 0
    output = capsys.readouterr()
    assert not output.err
    assert output.out == (
        "scanned: 6 records\n"
        "  label Yes: 1\n"
        "  label Maybe: 1\n"
        "  label No: 2\n"
        "  label Fit but not bid: 1\n"
        "  label (unlabelled): 1\n"
        "  group bid-on: 1\n"
        "  group no-bid: 2\n"
        "  group wrong-ask: 1\n"
        "  group (no group): 2\n"
    )


@pytest.mark.parametrize("name", ["golden", "traps", "dev", "holdout", "scanned"])
def test_duplicate_ids_refused(data: Path, capsys: pytest.CaptureFixture[str], name: str) -> None:
    row = record("duplicate", label="No", group="wrong-ask")
    write_records(data / f"{name}.jsonl", [row, row])
    capsys.readouterr()
    assert main(["set", "check", name]) == 1
    output = capsys.readouterr()
    error = output.err
    assert f"{name}: 2 records" in output.out
    assert "duplicate" in error
    assert "already" in error or "duplicate id" in error
    assert "PRIVATE" not in error


def test_invalid_record_does_not_echo_arbitrary_field_names(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (data / "scanned.jsonl").write_text('{"PRIVATE NOTICE TEXT": "anything"}\n')
    assert main(["set", "check", "scanned"]) == 1
    error = capsys.readouterr().err
    assert "scanned.jsonl:1" in error
    assert "PRIVATE" not in error


@pytest.mark.parametrize(("left", "right"), [("golden", "traps"), ("dev", "holdout")])
def test_overlaps_name_id_and_both_sets(
    data: Path, capsys: pytest.CaptureFixture[str], left: str, right: str
) -> None:
    row = record("overlap", label="No", group="wrong-ask")
    write_records(data / f"{left}.jsonl", [row])
    write_records(data / f"{right}.jsonl", [row])
    assert main(["set", "check", left]) == 1
    error = capsys.readouterr().err
    assert all(text in error for text in ("overlap", left, right))


@pytest.mark.parametrize("name", ["golden", "traps"])
@pytest.mark.parametrize("missing", ["label", "reason-none", "reason-blank"])
def test_required_labels_and_reasons(
    data: Path, capsys: pytest.CaptureFixture[str], name: str, missing: str
) -> None:
    row = record("missing", label="No", group="wrong-ask")
    if missing == "label":
        row = replace(row, label=None)
    else:
        row = replace(row, label_reason=None if missing == "reason-none" else " \t")
    write_records(data / f"{name}.jsonl", [row])
    assert main(["set", "check", name]) == 1
    error = capsys.readouterr().err
    assert "missing" in error and "label" in error
    if missing != "label":
        assert "reason" in error
    assert "PRIVATE" not in error


@pytest.mark.parametrize(("label", "group"), [("Yes", "bid-on"), ("No", None), ("No", "no-bid")])
def test_traps_must_be_no_wrong_ask(
    data: Path,
    capsys: pytest.CaptureFixture[str],
    label: Label,
    group: LabelGroup | None,
) -> None:
    write_records(data / "traps.jsonl", [record("bad-trap", label=label, group=group)])
    assert main(["set", "check", "traps"]) == 1
    error = capsys.readouterr().err
    assert all(text in error for text in ("bad-trap", "traps", "No", "wrong-ask"))


@pytest.mark.parametrize(
    ("label", "group"),
    [
        ("No", "bid-on"),
        ("Maybe", "bid-on"),
        ("Fit but not bid", "bid-on"),
        ("Yes", "no-bid"),
        ("Maybe", "no-bid"),
        ("Yes", "wrong-ask"),
        ("Maybe", "wrong-ask"),
        ("Fit but not bid", "wrong-ask"),
        (None, "bid-on"),
    ],
)
def test_group_label_contradictions(
    data: Path,
    capsys: pytest.CaptureFixture[str],
    label: Label | None,
    group: LabelGroup,
) -> None:
    write_records(data / "scanned.jsonl", [record("contradiction", label=label, group=group)])
    assert main(["set", "check", "scanned"]) == 1
    error = capsys.readouterr().err
    assert all(text in error for text in ("contradiction", group, "label"))


@pytest.mark.parametrize("part", ["dev", "holdout"])
@pytest.mark.parametrize("change", ["label", "text", "removed", "extra", "missing-file"])
def test_stale_parts_refuse_with_ids_and_split_instruction_without_writing(
    data: Path, capsys: pytest.CaptureFixture[str], part: str, change: str
) -> None:
    path = data / f"{part}.jsonl"
    rows = load_records(path)
    id = rows[0].id
    if change == "label":
        rows[0] = replace(rows[0], label="Maybe", label_group=None)
    elif change == "text":
        rows[0] = replace(rows[0], title="CHANGED PRIVATE TITLE")
    elif change == "removed":
        rows.pop(0)
    elif change == "extra":
        rows.append(record("extra"))
        id = "extra"
    if change == "missing-file":
        path.unlink()
    else:
        write_records(path, rows)
    before = {file: file.read_bytes() for file in data.iterdir()}
    assert main(["set", "check", part]) == 1
    error = capsys.readouterr().err
    assert part in error and "bids set split" in error
    assert id in error
    assert "PRIVATE" not in error
    assert {file: file.read_bytes() for file in data.iterdir()} == before


def test_new_source_ids_require_split(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = load_records(data / "golden.jsonl")
    write_records(data / "golden.jsonl", [*rows, record("new")])
    assert main(["set", "check"]) == 1
    error = capsys.readouterr().err
    assert "new" in error and "bids set split" in error


def test_removed_source_ids_require_split(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_records(data / "golden.jsonl", [])
    assert main(["set", "check"]) == 1
    error = capsys.readouterr().err
    assert "yes" in error and "other" in error and "bids set split" in error
    assert main(["set", "split"]) == 0
    assert main(["set", "check"]) == 0


def test_scanned_holdout_conflict_refused(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    row = load_records(data / "holdout.jsonl")[0]
    write_records(data / "scanned.jsonl", [row])
    assert main(["set", "check", "holdout"]) == 1
    error = capsys.readouterr().err
    assert row.id in error and "scanned" in error and "holdout" in error


def test_invalid_ledger_refused(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (data / "split.jsonl").write_text('{"id":"yes","part":"bad"}\n')
    assert main(["set", "check", "dev"]) == 1
    assert "assignment" in capsys.readouterr().err


def test_empty_source_sets_are_valid(data: Path) -> None:
    (data / "golden.jsonl").unlink()
    (data / "traps.jsonl").unlink()
    assert main(["set", "split"]) == 0
    assert main(["set", "check"]) == 0
