"""Load a set from its JSONL file (record 0003)."""

import json
import os
import tempfile
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import cast

from bids.dataset.record import RecordError, TenderRecord, record_from_dict


class DatasetError(ValueError):
    """A set file that cannot be loaded, with the file and, if applicable, line at fault."""

    def __init__(self, path: Path, line: int | None, problem: str) -> None:
        location = f"{path}:{line}" if line is not None else str(path)
        super().__init__(f"{location}: {problem}")
        self.path = path
        self.line = line


def load_records(path: Path) -> list[TenderRecord]:
    """Read every record in a JSONL set; blank lines are skipped.

    Raises DatasetError if the file cannot be read as UTF-8, or on the first
    line that is not a valid record or repeats an id already seen in the file.
    """
    records: list[TenderRecord] = []
    first_seen: dict[str, int] = {}
    try:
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
    except OSError as error:
        raise DatasetError(
            path, None, "cannot read file: check it exists and is readable"
        ) from error
    except UnicodeDecodeError as error:
        raise DatasetError(path, None, "not UTF-8 text: save the file as UTF-8") from error
    return records


def write_records(path: Path, records: list[TenderRecord]) -> None:
    """Replace a set in one step after writing the complete new file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as file:
            temporary = file.name
            for record in records:
                line = json.dumps(asdict(record), default=_json_date, ensure_ascii=False)
                file.write(line + "\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def _json_date(value: object) -> str:
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"cannot serialize {type(value).__name__}")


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
