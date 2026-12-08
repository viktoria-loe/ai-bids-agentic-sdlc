"""Importing labelled CSV rows into a JSONL set (#43)."""

import csv
import json
from pathlib import Path

import pytest

from bids.cli import main
from bids.dataset.load import load_records

FIELDS = ["id", "label", "label_reason", "label_group", "labeller"]


@pytest.fixture
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    monkeypatch.chdir(tmp_path)
    data = tmp_path / "data"
    data.mkdir()
    source = tmp_path / "source.jsonl"
    source.write_text(
        json.dumps(
            {
                "id": "n-1",
                "source": "fixture",
                "title": "Synthetic title",
                "description": "Synthetic description",
                "cpv_codes": ["72000000"],
                "deadline": "2027-01-29",
            }
        )
        + "\n"
        + json.dumps({"id": "n-2", "source": "fixture", "title": "Second"})
        + "\n",
        encoding="utf-8",
    )
    return source, tmp_path / "labels.csv", data / "dev.jsonl"


def write_csv(path: Path, rows: list[dict[str, str]], encoding: str = "utf-8-sig") -> None:
    with path.open("w", encoding=encoding, newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def invoke(source: Path, csv_path: Path, *extra: str) -> int:
    return main(["label", "import", str(csv_path), "--from", str(source), "--set", "dev", *extra])


@pytest.mark.parametrize("with_sample", [False, True])
def test_import_ignores_optional_sample_column(
    files: tuple[Path, Path, Path], with_sample: bool
) -> None:
    source, csv_path, target = files
    fields = [*FIELDS, "sample"] if with_sample else FIELDS
    with csv_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        row = {"id": "n-1", "label": "Yes", "labeller": "tester"}
        if with_sample:
            row["sample"] = "yes"
        writer.writerow(row)
    assert invoke(source, csv_path) == 0
    (record,) = load_records(target)
    assert (record.id, record.label, record.labeller) == ("n-1", "Yes", "tester")


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_import_preserves_full_notice_and_adds_label(
    files: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str], encoding: str
) -> None:
    source, csv_path, target = files
    write_csv(
        csv_path,
        [{"id": "n-1", "label": "Yes", "label_reason": "Café £1", "label_group": "bid-on"}],
        encoding,
    )
    assert invoke(source, csv_path, "--labeller", "tester") == 0
    record = load_records(target)[0]
    assert record.description == "Synthetic description"
    assert record.cpv_codes == ("72000000",)
    assert record.deadline is not None and record.deadline.isoformat() == "2027-01-29"
    assert (record.label, record.label_reason, record.label_group, record.labeller) == (
        "Yes",
        "Café £1",
        "bid-on",
        "tester",
    )
    from datetime import date

    assert record.labelled_on == date.today()
    out = capsys.readouterr().out
    assert "1 added" in out
    assert not any(text in out for text in ("Synthetic", "Café", "Yes", "tester"))


def test_duplicate_and_conflict_with_and_without_replace(
    files: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    source, csv_path, target = files
    write_csv(csv_path, [{"id": "n-1", "label": "Yes", "labeller": "tester"}])
    assert invoke(source, csv_path) == 0
    original = target.read_bytes()
    assert invoke(source, csv_path) == 0
    assert target.read_bytes() == original
    assert "1 unchanged" in capsys.readouterr().out

    write_csv(csv_path, [{"id": "n-1", "label": "No", "labeller": "tester"}])
    assert invoke(source, csv_path) == 0
    assert target.read_bytes() == original
    assert "n-1" in capsys.readouterr().out
    assert invoke(source, csv_path, "--replace") == 0
    assert load_records(target)[0].label == "No"
    assert "1 replaced" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("field", "value"), [("label_group", "wrong-ask"), ("label_reason", "New reason")]
)
def test_changed_label_details_conflict_until_replaced(
    files: tuple[Path, Path, Path],
    capsys: pytest.CaptureFixture[str],
    field: str,
    value: str,
) -> None:
    source, csv_path, target = files
    row = {"id": "n-1", "label": "No", "labeller": "tester"}
    write_csv(csv_path, [row])
    assert invoke(source, csv_path) == 0
    original = target.read_bytes()
    row[field] = value
    write_csv(csv_path, [row])
    assert invoke(source, csv_path) == 0
    assert target.read_bytes() == original
    assert "1 conflicts" in capsys.readouterr().out
    assert invoke(source, csv_path, "--replace") == 0
    assert getattr(load_records(target)[0], field) == value
    assert "1 replaced" in capsys.readouterr().out


def test_escaped_id_imports_the_original_source_notice(files: tuple[Path, Path, Path]) -> None:
    source, csv_path, target = files
    source.write_text(
        json.dumps({"id": "=id", "source": "fixture", "title": "=Synthetic"}) + "\n",
        encoding="utf-8",
    )
    write_csv(csv_path, [{"id": "'=id", "label": "Yes", "labeller": "tester"}])
    assert invoke(source, csv_path) == 0
    (record,) = load_records(target)
    assert (record.id, record.title) == ("=id", "=Synthetic")


def test_ambiguous_escaped_id_does_not_import_wrong_notice(
    files: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    source, csv_path, target = files
    source.write_text(
        "".join(
            json.dumps({"id": notice_id, "source": "fixture", "title": "Synthetic"}) + "\n"
            for notice_id in ("=id", "'=id")
        ),
        encoding="utf-8",
    )
    write_csv(csv_path, [{"id": "'=id", "label": "Yes", "labeller": "tester"}])
    assert invoke(source, csv_path) == 1
    assert not target.exists()
    assert f"{csv_path}:2:" in capsys.readouterr().err


def test_error_row_counts_csv_records_not_lines(
    files: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    source, csv_path, target = files
    with csv_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=[*FIELDS, "reasons"])
        writer.writeheader()
        writer.writerows(
            [
                {"id": "n-1", "label": "No", "labeller": "tester", "reasons": "one\ntwo"},
                {"id": "n-2", "label": "", "reasons": "one\ntwo"},
                {"id": "n-2", "label": "No", "labeller": "tester", "reasons": "one\ntwo"},
                {"id": "n-1", "label": "bad", "labeller": "tester", "reasons": "one\ntwo"},
            ]
        )
    assert invoke(source, csv_path) == 1
    assert f"{csv_path}:5: invalid label" in capsys.readouterr().err
    assert not target.exists()


def test_an_existing_unlabelled_notice_can_receive_a_label(files: tuple[Path, Path, Path]) -> None:
    source, csv_path, target = files
    target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    write_csv(csv_path, [{"id": "n-1", "label": "Yes", "labeller": "tester"}])
    assert invoke(source, csv_path) == 0
    assert load_records(target)[0].label == "Yes"


@pytest.mark.parametrize(
    ("row", "problem"),
    [
        ({"id": "missing", "label": "Yes", "labeller": "tester"}, "id"),
        ({"id": "n-2", "label": "yes", "labeller": "tester"}, "label"),
        ({"id": "n-2", "label": "Yes", "label_group": "bad", "labeller": "tester"}, "group"),
        ({"id": "n-2", "label": "No", "label_group": "bid-on", "labeller": "tester"}, "group"),
        ({"id": "n-2", "label": "Yes", "label_group": "no-bid", "labeller": "tester"}, "group"),
        (
            {"id": "n-2", "label": "Maybe", "label_group": "wrong-ask", "labeller": "tester"},
            "group",
        ),
        ({"id": "n-2", "label": "Yes"}, "labeller"),
    ],
)
def test_bad_row_leaves_set_unchanged(
    files: tuple[Path, Path, Path],
    capsys: pytest.CaptureFixture[str],
    row: dict[str, str],
    problem: str,
) -> None:
    source, csv_path, target = files
    target.write_text('{"id":"existing","source":"fixture","title":"Existing"}\n', encoding="utf-8")
    original = target.read_bytes()
    write_csv(csv_path, [{"id": "n-1", "label": "Yes", "labeller": "tester"}, row])
    assert invoke(source, csv_path) == 1
    assert target.read_bytes() == original
    error = capsys.readouterr().err
    assert f"{csv_path}:3:" in error
    assert problem in error


def test_non_utf8_csv_fails_with_a_hint(
    files: tuple[Path, Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    source, csv_path, target = files
    csv_path.write_bytes(b"id,label\nn-1,\xff\n")
    assert invoke(source, csv_path) == 1
    error = capsys.readouterr().err
    assert str(csv_path) in error
    assert "CSV UTF-8" in error
    assert not target.exists()


def test_failed_atomic_replace_keeps_the_old_set(
    files: tuple[Path, Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source, csv_path, target = files
    target.write_text('{"id":"existing","source":"fixture","title":"Existing"}\n', encoding="utf-8")
    original = target.read_bytes()
    write_csv(csv_path, [{"id": "n-1", "label": "Yes", "labeller": "tester"}])

    def fail_replace(_src: object, _dst: object) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr("bids.dataset.load.os.replace", fail_replace)
    assert invoke(source, csv_path) == 1
    assert target.read_bytes() == original
    assert list(target.parent.iterdir()) == [target]
    assert "replace failed" in capsys.readouterr().err
