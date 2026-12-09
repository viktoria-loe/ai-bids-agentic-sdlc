"""Stable, stratified dev and hold-out assignments (record 0011)."""

import json
import os
import random
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Literal, cast

from bids.dataset.load import DatasetError, load_records, write_records
from bids.dataset.record import Label, LabelGroup, TenderRecord

Part = Literal["dev", "holdout"]
Stratum = tuple[Label, LabelGroup | None]


def _optional_records(path: Path) -> list[TenderRecord]:
    if not path.exists():
        return []
    return load_records(path)


def load_assignments(path: Path) -> dict[str, tuple[Part, str]]:
    """Read the retained split ledger, validating each assignment."""
    if not path.exists():
        return {}
    result: dict[str, tuple[Part, str]] = {}
    try:
        with path.open(encoding="utf-8") as file:
            for number, line in enumerate(file, 1):
                if not line.strip():
                    continue
                try:
                    row: object = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError
                    values = cast("dict[str, object]", row)
                    id, part, assigned = values["id"], values["part"], values["assigned_on"]
                    if (
                        not isinstance(id, str)
                        or not id.strip()
                        or part not in ("dev", "holdout")
                        or not isinstance(assigned, str)
                        or date.fromisoformat(assigned).isoformat() != assigned
                        or id in result
                    ):
                        raise ValueError
                    result[id] = (part, assigned)
                except (ValueError, KeyError, TypeError) as error:
                    raise DatasetError(path, number, "invalid or duplicate assignment") from error
    except UnicodeDecodeError as error:
        raise DatasetError(path, None, "not UTF-8 text") from error
    return result


def _write_assignments(path: Path, assignments: dict[str, tuple[Part, str]]) -> None:
    content = "".join(
        json.dumps({"id": id, "part": part, "assigned_on": assigned}, ensure_ascii=False) + "\n"
        for id, (part, assigned) in sorted(assignments.items())
    )
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as file:
            temporary = file.name
            file.write(content)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def assigned_records(
    records: list[TenderRecord], assignments: dict[str, tuple[Part, str]]
) -> dict[str, list[TenderRecord]]:
    """Select current records for each part, leaving out unassigned and removed ids."""
    return {
        part: sorted(
            (r for r in records if r.id in assignments and assignments[r.id][0] == part),
            key=lambda r: r.id,
        )
        for part in ("dev", "holdout")
    }


def split_sets(data: Path, *, seed: int) -> None:
    """Assign new IDs without moving old ones and rebuild both sets."""
    records = _optional_records(data / "golden.jsonl") + _optional_records(data / "traps.jsonl")
    scanned = {record.id for record in _optional_records(data / "scanned.jsonl")}
    assignments = load_assignments(data / "split.jsonl")
    unlabelled = sorted(record.id for record in records if record.label is None)
    if unlabelled:
        raise ValueError(f"unlabelled ids: {', '.join(repr(id) for id in unlabelled)}")
    ids = [record.id for record in records]
    if len(set(ids)) != len(ids):
        raise ValueError("the same id occurs in golden and traps")
    conflicts = sorted(
        id for id in scanned if id in assignments and assignments[id][0] == "holdout"
    )
    if conflicts:
        raise ValueError(
            f"scanned ids already in holdout: {', '.join(repr(id) for id in conflicts)}"
        )

    strata: dict[Stratum, list[TenderRecord]] = defaultdict(list)
    for record in records:
        if record.label is not None:
            strata[(record.label, record.label_group)].append(record)
    rng = random.Random(seed)  # noqa: S311 -- reproducible dataset allocation, not security
    today = date.today().isoformat()
    summaries: list[tuple[Stratum, int, int, int]] = []
    for stratum in sorted(strata, key=lambda item: (item[0], item[1] or "")):
        members = strata[stratum]
        counts = {"dev": 0, "holdout": 0}
        for record in members:
            if record.id in assignments:
                counts[assignments[record.id][0]] += 1
        new = sorted(
            (record for record in members if record.id not in assignments), key=lambda r: r.id
        )
        for record in new:
            if record.id in scanned:
                assignments[record.id] = ("dev", today)
                counts["dev"] += 1
        remaining = [record for record in new if record.id not in scanned]
        rng.shuffle(remaining)
        for record in remaining:
            if counts["dev"] == counts["holdout"]:
                part: Part = rng.choice(("dev", "holdout"))
            else:
                part = "dev" if counts["dev"] < counts["holdout"] else "holdout"
            assignments[record.id] = (part, today)
            counts[part] += 1
        summaries.append((stratum, counts["dev"], counts["holdout"], len(new)))

    outputs = assigned_records(records, assignments)
    _write_assignments(data / "split.jsonl", assignments)
    for output_part, selected in outputs.items():
        path = data / f"{output_part}.jsonl"
        try:
            unchanged = path.exists() and load_records(path) == selected
        except DatasetError:
            unchanged = False
        if not unchanged:
            write_records(path, selected)
    for (label, group), dev, holdout, new_count in summaries:
        print(f"{label} / {group or '(no group)'}: dev {dev}, holdout {holdout}, new {new_count}")
