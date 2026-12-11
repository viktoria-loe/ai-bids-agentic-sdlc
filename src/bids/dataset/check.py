"""Read-only set checks and counts (records 0005, 0009 and 0011)."""

import json
from collections import Counter
from pathlib import Path
from typing import cast

from bids.dataset.load import DatasetError
from bids.dataset.record import LABEL_GROUPS, LABELS, RecordError, TenderRecord, record_from_dict
from bids.dataset.split import assigned_records, load_assignments

_DEFAULT_SETS = ("golden", "traps", "dev", "holdout")
_GROUP_LABELS = {
    "bid-on": ("Yes",),
    "no-bid": ("No", "Fit but not bid"),
    "wrong-ask": ("No",),
}


def _ids(ids: set[str]) -> str:
    return ", ".join(repr(id) for id in sorted(ids))


def _counts(name: str, records: list[TenderRecord]) -> None:
    labels = Counter(record.label for record in records)
    groups = Counter(record.label_group for record in records)
    print(f"{name}: {len(records)} records")
    for label in (*LABELS, None):
        print(f"  label {label or '(unlabelled)'}: {labels[label]}")
    for group in (*LABEL_GROUPS, None):
        print(f"  group {group or '(no group)'}: {groups[group]}")


def _records(path: Path) -> list[TenderRecord]:
    records: list[TenderRecord] = []
    try:
        with path.open(encoding="utf-8") as file:
            for number, line in enumerate(file, 1):
                if line.strip():
                    try:
                        row: object = json.loads(line)
                        if not isinstance(row, dict):
                            raise ValueError
                        records.append(record_from_dict(cast("dict[str, object]", row)))
                    except (ValueError, RecordError) as error:
                        raise DatasetError(path, number, "invalid tender record") from error
    except OSError as error:
        raise DatasetError(
            path, None, "cannot read file: check it exists and is readable"
        ) from error
    except UnicodeDecodeError as error:
        raise DatasetError(path, None, "not UTF-8 text") from error
    return records


def check_sets(data: Path, name: str | None = None) -> None:
    """Check selected sets, raising ValueError on refusal without changing any file."""
    if name is not None and (not (name.isascii() and name.isidentifier()) or name == "split"):
        raise ValueError("set must be a simple record-set name, not split")
    names = (name,) if name is not None else _DEFAULT_SETS
    needed = set(names)
    if needed & {"golden", "traps", "dev", "holdout"}:
        needed.update(("golden", "traps"))
    if needed & {"dev", "holdout"}:
        needed.update(("dev", "holdout", "scanned"))
    sets: dict[str, list[TenderRecord]] = {}
    errors: list[str] = []
    for selected in sorted(needed):
        path = data / f"{selected}.jsonl"
        required = selected in names and not (name is None and selected in ("golden", "traps"))
        try:
            sets[selected] = _records(path) if path.exists() or required else []
        except DatasetError as error:
            errors.append(str(error))
    for selected, records in sets.items():
        duplicates = {id for id, count in Counter(row.id for row in records).items() if count > 1}
        if duplicates:
            errors.append(f"{selected}: duplicate ids: {_ids(duplicates)}")

    for selected in names:
        if selected not in sets:
            continue
        records = sets[selected]
        _counts(selected, records)
        for row in records:
            if selected in ("golden", "traps"):
                if row.label is None:
                    errors.append(f"{selected}: missing label for id {row.id!r}")
                if not row.label_reason or not row.label_reason.strip():
                    errors.append(f"{selected}: missing label reason for id {row.id!r}")
            if selected == "traps" and (row.label != "No" or row.label_group != "wrong-ask"):
                errors.append(f"traps: id {row.id!r} must have label No and group wrong-ask")
            if row.label_group is not None and row.label not in _GROUP_LABELS[row.label_group]:
                allowed = " or ".join(_GROUP_LABELS[row.label_group])
                errors.append(
                    f"{selected}: id {row.id!r} group {row.label_group} requires label {allowed}"
                )

    for left, right in (("golden", "traps"), ("dev", "holdout")):
        if left in sets and right in sets:
            overlap = {row.id for row in sets[left]} & {row.id for row in sets[right]}
            if overlap:
                errors.append(f"ids in both {left} and {right}: {_ids(overlap)}")

    parts = set(names) & {"dev", "holdout"}
    if parts and all(source in sets for source in ("golden", "traps", "scanned")):
        assignments = load_assignments(data / "split.jsonl")
        conflicts = {
            row.id
            for row in sets["scanned"]
            if row.id in assignments and assignments[row.id][0] == "holdout"
        }
        if conflicts:
            errors.append(f"scanned ids already in holdout: {_ids(conflicts)}")
        source_records = sets["golden"] + sets["traps"]
        sources = {row.id: row for row in source_records}
        outputs = assigned_records(source_records, assignments)
        unassigned = sources.keys() - assignments.keys()
        for part in sorted(parts):
            expected = {row.id: row for row in outputs[part]}
            actual = {row.id: row for row in sets.get(part, [])}
            changed = {
                id for id in expected.keys() | actual.keys() if expected.get(id) != actual.get(id)
            } | unassigned
            if changed or not (data / f"{part}.jsonl").exists():
                errors.append(f"{part}: out of date ids: {_ids(changed)}; run bids set split")
    if errors:
        raise ValueError("; ".join(errors))
