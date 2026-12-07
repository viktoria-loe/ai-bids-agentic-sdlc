"""Compare completed evaluation repeats without calling the assessor."""

import json
import math
import tomllib
from importlib.resources import files
from pathlib import Path
from typing import cast

from bids.dataset.load import load_records
from bids.dataset.record import TenderRecord
from bids.evals import measures
from bids.evals.report import read_repeats, score_run


def _value(value: float | int | str, *, cost: bool = False, delta: bool = False) -> str:
    if not isinstance(value, float):
        return str(value)
    if cost:
        return f"{'+' if delta and value > 0 else ''}£{value:.4f}"
    return f"{value:+.1%}" if delta else f"{value:.1%}"


def _better(a: dict[str, measures.Result], b: dict[str, measures.Result]) -> str:
    improved: str | None = None
    unknown: str | None = None
    for name in ("Recall on Yes", "Yes to wrong asks", "Agreement", "Stability"):
        before, after = a[name]["value"], b[name]["value"]
        base = int(b[name]["count"])
        if not isinstance(before, float) or not isinstance(after, float):
            if base:
                unknown = name
            continue
        change = after - before
        if name == "Yes to wrong asks":
            change = -change
        margin = 1 / base
        if change < -margin and not math.isclose(change, -margin, abs_tol=1e-12):
            return f"Mixed: a quality measure got worse ({name})"
        if change > margin and not math.isclose(change, margin, abs_tol=1e-12):
            improved = name

    before_cost, after_cost = a["Cost per week"]["value"], b["Cost per week"]["value"]
    target = tomllib.loads(
        files("bids.assess").joinpath("defaults.toml").read_text(encoding="utf-8")
    )["targets"]["cost_per_week_gbp"]
    if not isinstance(after_cost, float) or after_cost >= target:
        return "Not better (Cost per week)"
    if unknown:
        return f"Not better ({unknown} not measured)"
    if improved:
        return f"Better ({improved})"
    if isinstance(before_cost, float) and after_cost < before_cost:
        return "Better (Cost per week)"
    return "Not better (Cost per week did not fall; no quality measure improved)"


def compare_runs(run_a: Path, run_b: Path) -> None:
    """Print a safe comparison and write its notice details into run B."""
    metadata = [
        cast(dict[str, object], json.loads((run / "eval.json").read_text(encoding="utf-8")))
        for run in (run_a, run_b)
    ]
    for run, meta in zip((run_a, run_b), metadata, strict=True):
        if not int(cast(int, meta["completed_repeats"])):
            raise ValueError(f"run {run} has no finished repeat")
    set_a, set_b = (Path(cast(str, meta["set_path"])) for meta in metadata)
    ids_a, ids_b = (cast(list[str], meta["notice_ids"]) for meta in metadata)
    if set_a.resolve() != set_b.resolve() or set(ids_a) != set(ids_b):
        raise ValueError(
            f"runs have different sets or notices: {set_a} ({len(ids_a)} notices); "
            f"{set_b} ({len(ids_b)} notices)"
        )
    records_by_id = {record.id: record for record in load_records(set_a)}
    missing = set(ids_a) - records_by_id.keys()
    if missing:
        raise ValueError(f"the set no longer contains {len(missing)} original notices")
    records = [records_by_id[notice_id] for notice_id in ids_a]
    repeats_a, repeats_b = (
        read_repeats(run, meta) for run, meta in zip((run_a, run_b), metadata, strict=True)
    )
    scores_a = score_run(records, repeats_a, metadata[0])
    scores_b = score_run(records, repeats_b, metadata[1])

    print(f"| Measure | {run_a.name} | {run_b.name} | Change | Labelled A | Labelled B |")
    print("| --- | --- | --- | --- | --- | --- |")
    for name, result_a in scores_a.items():
        result_b = scores_b[name]
        va, vb = result_a["value"], result_b["value"]
        delta: float | str = vb - va if isinstance(va, float) and isinstance(vb, float) else "n/a"
        cost = name == "Cost per week"
        print(
            f"| {name} | {_value(va, cost=cost)} | {_value(vb, cost=cost)} | "
            f"{_value(delta, cost=cost, delta=True)} | "
            f"{result_a['labelled']} | {result_b['labelled']} |"
        )
    print(f"| Result | {_better(scores_a, scores_b)} | | | | |")

    def verdicts(repeats: measures.Repeats, notice_id: str) -> list[str]:
        return [
            cast(str, next(row["verdict"] for row in repeat if row["id"] == notice_id))
            for repeat in repeats
        ]

    changed: list[tuple[TenderRecord, list[str], list[str]]] = []
    for record in records:
        va, vb = verdicts(repeats_a, record.id), verdicts(repeats_b, record.id)
        if va != vb and not (len(set(va + vb)) == 1):
            changed.append((record, va, vb))
    print(f"\nChanged verdicts: {len(changed)} notices")
    lines = [
        "# Changed verdicts",
        "",
        "| ID | Title | Run A | Run B | Label |",
        "| --- | --- | --- | --- | --- |",
    ]
    for record, va, vb in changed:
        before, after = " ".join(va), " ".join(vb)
        print(f"{record.id}: {before} -> {after}")
        title = record.title.replace("|", r"\|").replace("\n", " ").replace("\r", " ")
        notice_id = record.id.replace("|", r"\|").replace("\n", " ").replace("\r", " ")
        lines.append(
            f"| {notice_id} | {title} | {before} | {after} | {record.label or 'unlabelled'} |"
        )
    output = run_b / f"compare-{run_a.name}.md"
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Details: {output}")
