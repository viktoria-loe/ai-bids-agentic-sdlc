"""Loading a JSONL set into tender records (records 0003 and 0009, #29)."""

import json
from datetime import date
from pathlib import Path

import pytest

from bids.dataset.load import DatasetError, load_records
from bids.dataset.record import TenderRecord

MINIMAL = {"id": "n-1", "source": "fixture", "title": "A notice"}


def write_set(tmp_path: Path, *lines: str) -> Path:
    path = tmp_path / "set.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def line(**fields: object) -> str:
    return json.dumps(fields)


def test_a_line_with_every_field_loads_as_a_record(tmp_path: Path) -> None:
    path = write_set(
        tmp_path,
        line(
            id="n-1",
            source="fixture",
            url="https://example.org/notices/n-1",
            title="AI document triage",
            buyer="Example County Council",
            description="Build a service that sorts incoming documents.",
            cpv_codes=["72000000", "48000000"],
            value=250000,
            deadline="2027-01-29",
            notice_type="UK4",
            document_paths=["docs/n-1/specification.pdf"],
            label="Fit but not bid",
            label_reason="Fits; passed for capacity.",
            label_group="no-bid",
            labeller="fixture",
            labelled_on="2026-12-04",
        ),
    )

    assert load_records(path) == [
        TenderRecord(
            id="n-1",
            source="fixture",
            url="https://example.org/notices/n-1",
            title="AI document triage",
            buyer="Example County Council",
            description="Build a service that sorts incoming documents.",
            cpv_codes=("72000000", "48000000"),
            value=250000.0,
            deadline=date(2027, 1, 29),
            notice_type="UK4",
            document_paths=("docs/n-1/specification.pdf",),
            label="Fit but not bid",
            label_reason="Fits; passed for capacity.",
            label_group="no-bid",
            labeller="fixture",
            labelled_on=date(2026, 12, 4),
        )
    ]


def test_optional_fields_default_to_empty(tmp_path: Path) -> None:
    path = write_set(tmp_path, json.dumps(MINIMAL))

    (record,) = load_records(path)

    assert record == TenderRecord(id="n-1", source="fixture", title="A notice")
    assert record.cpv_codes == ()
    assert record.document_paths == ()
    assert record.label is None
    assert record.value is None


def test_null_optional_fields_load_as_empty(tmp_path: Path) -> None:
    path = write_set(tmp_path, line(**MINIMAL, label=None, cpv_codes=None, deadline=None))

    (record,) = load_records(path)

    assert record == TenderRecord(id="n-1", source="fixture", title="A notice")


def test_blank_lines_are_skipped(tmp_path: Path) -> None:
    path = write_set(tmp_path, "", line(**MINIMAL), "   ", line(**{**MINIMAL, "id": "n-2"}))

    assert [record.id for record in load_records(path)] == ["n-1", "n-2"]


def test_a_missing_file_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "missing.jsonl"

    with pytest.raises(DatasetError) as caught:
        load_records(path)

    assert path.name in str(caught.value)


def test_a_directory_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "directory"
    path.mkdir()

    with pytest.raises(DatasetError) as caught:
        load_records(path)

    assert path.name in str(caught.value)


def test_a_non_utf8_file_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "non-utf8.jsonl"
    path.write_bytes(b"\xff")

    with pytest.raises(DatasetError) as caught:
        load_records(path)

    assert path.name in str(caught.value)


def test_a_line_missing_id_names_the_file_and_line(tmp_path: Path) -> None:
    path = write_set(tmp_path, line(**MINIMAL), line(source="fixture", title="No id"))

    with pytest.raises(DatasetError) as caught:
        load_records(path)

    assert caught.value.path == path
    assert caught.value.line == 2
    assert str(caught.value) == f'{path}:2: missing "id"'


def test_a_malformed_json_line_names_the_file_and_line(tmp_path: Path) -> None:
    path = write_set(tmp_path, line(**MINIMAL), '{"id": "n-2", "source": ')

    with pytest.raises(DatasetError) as caught:
        load_records(path)

    assert caught.value.line == 2
    assert str(caught.value).startswith(f"{path}:2: not valid JSON")


@pytest.mark.parametrize(
    ("bad_line", "message"),
    [
        ("[1, 2]", "not a JSON object"),
        (line(id="n-2", title="No source"), 'missing "source"'),
        (line(id="n-2", source="fixture"), 'missing "title"'),
        (line(**{**MINIMAL, "id": ""}), 'missing "id"'),
        (line(**{**MINIMAL, "id": 7}), '"id" must be text'),
        (line(**MINIMAL, buyr="Typo"), 'unknown field "buyr"'),
        (line(**MINIMAL, cpv_codes="72000000"), '"cpv_codes" must be a list of text'),
        (line(**MINIMAL, cpv_codes=[72000000]), '"cpv_codes" must be a list of text'),
        (line(**MINIMAL, value="250000"), '"value" must be a number'),
        (line(**MINIMAL, value=True), '"value" must be a number'),
        (line(**MINIMAL, deadline="29/01/2027"), '"deadline" must be a date, YYYY-MM-DD'),
        (line(**MINIMAL, labelled_on="2026-13-01"), '"labelled_on" must be a date, YYYY-MM-DD'),
        (line(**MINIMAL, label="yes"), '"label" must be one of Yes, Maybe, No, Fit but not bid'),
        (
            line(**MINIMAL, label="No", label_group="wrong ask"),
            '"label_group" must be one of bid-on, no-bid, wrong-ask',
        ),
    ],
)
def test_a_bad_line_names_the_file_line_and_problem(
    tmp_path: Path, bad_line: str, message: str
) -> None:
    path = write_set(tmp_path, line(**MINIMAL), bad_line)

    with pytest.raises(DatasetError) as caught:
        load_records(path)

    assert caught.value.line == 2
    assert str(caught.value) == f"{path}:2: {message}"


def test_an_id_seen_twice_names_both_lines(tmp_path: Path) -> None:
    other = line(**{**MINIMAL, "id": "n-2"})
    path = write_set(tmp_path, line(**MINIMAL), other, line(**MINIMAL))

    with pytest.raises(DatasetError) as caught:
        load_records(path)

    assert str(caught.value) == f'{path}:3: id "n-1" already on line 1'
