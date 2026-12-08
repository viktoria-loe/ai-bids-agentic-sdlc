"""Run local evaluations and retain the facts needed for later rescoring."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import IO

from bids.assess.assessor import Assessor
from bids.assess.config import Caps, Price, RuleFilterSettings
from bids.assess.rule_filter import keeps
from bids.assess.run import run_assess
from bids.dataset.load import load_records
from bids.dataset.record import TenderRecord
from bids.evals.holdout import log_use
from bids.evals.report import write_report


def run_eval(
    records: list[TenderRecord],
    assessor: Assessor,
    *,
    set_path: Path,
    repeats: int,
    caps: Caps,
    rule_filter: RuleFilterSettings,
    sample_turned_down: int,
    price: Price,
    runs_dir: Path,
    run_id: str,
    deployment: str,
    commit: str,
    final_reason: str | None = None,
) -> Path:
    """Assess each repeat with the remaining shared budget."""
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True)
    if final_reason is not None:
        log_use(runs_dir, run_id=run_id, commit=commit, reason=final_reason)
    metadata: dict[str, object] = {
        "set_path": str(set_path.resolve()),
        "notice_ids": [record.id for record in records],
        "requested_repeats": repeats,
        "completed_repeats": 0,
        "stopped_by": None,
        "model_call_ids": [],
        "repeat_costs": [],
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_gbp": 0.0,
        "errors": 0,
    }
    calls: list[list[str]] = []
    costs: list[float] = []
    assessed = read = kept = tokens_in = tokens_out = errors = 0
    total_cost = 0.0
    with (run_dir / "run.log").open("w", encoding="utf-8") as log:
        _log(
            log,
            event="start",
            run_id=run_id,
            command="eval",
            options={
                "file": str(set_path),
                "repeats": repeats,
                "max_notices": caps.max_notices,
                "max_cost_gbp": caps.max_cost_gbp,
                "deployment": deployment,
            },
            commit=commit,
        )
        for number in range(1, repeats + 1):
            try:
                result = run_assess(
                    records,
                    assessor,
                    caps=Caps(caps.max_notices - assessed, caps.max_cost_gbp - total_cost),
                    rule_filter=rule_filter,
                    price=price,
                    sample_turned_down=sample_turned_down,
                    runs_dir=run_dir,
                    run_id=f"repeat-{number}",
                    sample_seed=f"{run_id}-repeat-{number}",
                    options={"file": str(set_path), "deployment": deployment},
                    commit=commit,
                )
            except Exception as error:
                _log(log, event="failed", run_id=run_id, error=repr(error))
                raise
            read += result.read
            kept += result.kept
            assessed += result.assessed
            tokens_in += result.tokens_in
            tokens_out += result.tokens_out
            total_cost += result.cost_gbp
            errors += result.errors
            if result.stopped_by:
                metadata["stopped_by"] = result.stopped_by
                break
            metadata["completed_repeats"] = number
            calls.append([record.id for record in records if keeps(record, rule_filter)])
            costs.append(result.cost_gbp)
        metadata["model_call_ids"] = calls
        metadata["repeat_costs"] = costs
        metadata["tokens_in"] = tokens_in
        metadata["tokens_out"] = tokens_out
        metadata["cost_gbp"] = total_cost
        metadata["errors"] = errors
        _log(
            log,
            event="end",
            run_id=run_id,
            read=read,
            kept=kept,
            assessed=assessed,
            errors=metadata["errors"],
            tokens_in=metadata["tokens_in"],
            tokens_out=metadata["tokens_out"],
            cost_gbp=metadata["cost_gbp"],
            stopped_by=metadata["stopped_by"],
        )
    (run_dir / "eval.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    write_report(run_dir, records, metadata)
    return run_dir


def rescore(run_dir: Path) -> None:
    """Score the original notices against the current set, without an assessor."""
    metadata = json.loads((run_dir / "eval.json").read_text(encoding="utf-8"))
    records = {record.id: record for record in load_records(Path(metadata["set_path"]))}
    missing = set(metadata["notice_ids"]) - records.keys()
    if missing:
        raise ValueError(f"the set no longer contains {len(missing)} original notices")
    write_report(run_dir, [records[notice_id] for notice_id in metadata["notice_ids"]], metadata)


def _log(log: IO[str], *, event: str, **entry: object) -> None:
    log.write(json.dumps({"event": event, "time": datetime.now(UTC).isoformat(), **entry}) + "\n")
    log.flush()
