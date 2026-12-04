"""Load a set from its JSONL file (record 0003)."""

import json
from pathlib import Path
from typing import cast

from bids.dataset.record import RecordError, TenderRecord, record_from_dict


class DatasetError(ValueError):
    """A set file that cannot be loaded, with the file and line at fault."""

    def __init__(self, path: Path, line: int, problem: str) -> None:
        super().__init__(f"{path}:{line}: {problem}")
        self.path = path
        self.line = line


def load_records(path: Path) -> list[TenderRecord]:
    """Read every record in a JSONL set; blank lines are skipped.

    Raises DatasetError on the first line that is not a valid record, or that
    repeats an id already seen in the file.
    """
    records: list[TenderRecord] = []
    first_seen: dict[str, int] = {}
    with path.open(encoding="utf-8") as lines:
        for number, text in enumerate(lines, start=1):
            if not text.strip():
                continue
            record = _parse_line(path, number, text)
            if record.id in first_seen:
                raise DatasetError(
                    path, number, f'id "{record.id}" already on line {first_seen[record.id]}'
                )
            first_seen[record.id] = number
            records.append(record)
    return records


def _parse_line(path: Path, number: int, text: str) -> TenderRecord:
    try:
        data: object = json.loads(text)
    except json.JSONDecodeError as error:
        raise DatasetError(path, number, f"not valid JSON: {error.msg}") from error
    if not isinstance(data, dict):
        raise DatasetError(path, number, "not a JSON object")
    try:
        return record_from_dict(cast("dict[str, object]", data))
    except RecordError as error:
        raise DatasetError(path, number, str(error)) from error
