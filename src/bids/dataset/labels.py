"""Import human labels from an assess run's CSV."""

import csv
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from bids.dataset.load import DatasetError, load_records, write_records
from bids.dataset.record import LABEL_GROUPS, LABELS, TenderRecord

_GROUP_LABELS = {
    "bid-on": ("Yes",),
    "no-bid": ("No", "Fit but not bid"),
    "wrong-ask": ("No",),
}


@dataclass(frozen=True, slots=True)
class ImportResult:
    added: int
    unchanged: int
    replaced: int
    conflicts: tuple[str, ...]


def spreadsheet_safe(value: str) -> str:
    """Prevent text from being interpreted as a spreadsheet formula."""
    if value and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def import_labels(
    csv_path: Path,
    source_path: Path,
    set_path: Path,
    *,
    labeller: str | None,
    replace_existing: bool,
) -> ImportResult:
    """Validate all labelled rows, then atomically update the destination set."""
    source = {record.id: record for record in load_records(source_path)}
    escaped_ids: dict[str, list[str]] = {}
    for notice_id in source:
        escaped_ids.setdefault(spreadsheet_safe(notice_id), []).append(notice_id)
    records = load_records(set_path) if set_path.exists() else []
    positions = {record.id: index for index, record in enumerate(records)}
    added = unchanged = replaced = 0
    conflicts: list[str] = []
    row_number = 1
    try:
        with csv_path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)
            if reader.fieldnames is None or not {"id", "label"} <= set(reader.fieldnames):
                raise DatasetError(csv_path, 1, 'CSV must have "id" and "label" columns')
            while True:
                row_number += 1
                try:
                    row = next(reader)
                except StopIteration:
                    break
                label = (row.get("label") or "").strip()
                if not label:
                    continue
                record = _labelled_record(row, csv_path, row_number, source, escaped_ids, labeller)
                index = positions.get(record.id)
                if index is None:
                    positions[record.id] = len(records)
                    records.append(record)
                    added += 1
                elif (
                    records[index].label,
                    records[index].label_reason,
                    records[index].label_group,
                ) == (record.label, record.label_reason, record.label_group):
                    unchanged += 1
                elif records[index].label is not None and not replace_existing:
                    conflicts.append(record.id)
                else:
                    records[index] = record
                    replaced += 1
    except UnicodeDecodeError as error:
        raise DatasetError(csv_path, None, "not UTF-8: save the file as CSV UTF-8") from error
    except csv.Error as error:
        raise DatasetError(csv_path, row_number, "invalid CSV") from error
    except OSError as error:
        raise DatasetError(
            csv_path, None, "cannot read file: check it exists and is readable"
        ) from error
    if added or replaced:
        write_records(set_path, records)
    return ImportResult(added, unchanged, replaced, tuple(conflicts))


def _labelled_record(
    row: dict[str, str | list[str] | None],
    path: Path,
    number: int,
    source: dict[str, TenderRecord],
    escaped_ids: dict[str, list[str]],
    default_labeller: str | None,
) -> TenderRecord:
    def field(name: str) -> str:
        value = row.get(name)
        return value.strip() if isinstance(value, str) else ""

    raw_id = row.get("id")
    notice_id = raw_id if isinstance(raw_id, str) else ""
    candidates = set(escaped_ids.get(notice_id, []))
    if notice_id in source:
        candidates.add(notice_id)
    if len(candidates) > 1:
        raise DatasetError(path, number, "ambiguous escaped id in the --from file")
    if not candidates:
        raise DatasetError(path, number, "id not found in the --from file")
    notice_id = candidates.pop()
    label = field("label")
    if label not in LABELS:
        raise DatasetError(path, number, "invalid label")
    group = field("label_group")
    if group and group not in LABEL_GROUPS:
        raise DatasetError(path, number, "invalid label_group")
    if group and label not in _GROUP_LABELS[group]:
        raise DatasetError(path, number, "label_group contradicts label")
    labeller = field("labeller") or (default_labeller or "").strip()
    if not labeller:
        raise DatasetError(path, number, "missing labeller")
    return replace(
        source[notice_id],
        label=label,
        label_reason=field("label_reason") or None,
        label_group=group if group else None,
        labeller=labeller,
        labelled_on=date.today(),
    )
