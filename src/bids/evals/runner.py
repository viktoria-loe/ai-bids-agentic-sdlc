"""Run local evaluations and retain the facts needed for later rescoring."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO

from bids.assess.assessor import Assessment, Assessor
from bids.assess.config import Caps, Price, RuleFilterSettings
from bids.assess.rule_filter import keeps
from bids.assess.run import run_assess
from bids.dataset.load import load_records
from bids.dataset.record import TenderRecord
from bids.evals.holdout import log_use
from bids.evals.judge import Judge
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
    judge: Judge | None = None,
    judge_price: Price | None = None,
    judge_deployment: str | None = None,
) -> Path:
    """Assess each repeat with the remaining shared budget."""
    if judge is not None:
        if judge_price is None or not judge_deployment:
            raise ValueError("judge price and deployment are required")
        if judge_deployment == deployment:
            raise ValueError("judge deployment must differ from the assessor deployment")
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
        "judge_deployment": judge_deployment,
        "judge_cost_gbp": 0.0,
        "assessor_cost_gbp": 0.0,
    }
    calls: list[list[str]] = []
    costs: list[float] = []
    assessed = read = kept = tokens_in = tokens_out = errors = 0
    total_cost = 0.0
    judge_state = _JudgeState()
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
                "judge_deployment": judge_deployment,
            },
            commit=commit,
        )
        for number in range(1, repeats + 1):
            try:
                if number == 1 and judge is not None and judge_price is not None:
                    with (run_dir / "judge.jsonl").open("w", encoding="utf-8") as answers:
                        result = run_assess(
                            records,
                            _JudgingAssessor(
                                assessor,
                                judge,
                                price,
                                judge_price,
                                caps.max_cost_gbp,
                                judge_state,
                                answers,
                            ),
                            caps=Caps(caps.max_notices - assessed, caps.max_cost_gbp - total_cost),
                            rule_filter=rule_filter,
                            price=_CombinedPrice(
                                price.input_per_million_gbp,
                                price.output_per_million_gbp,
                                judge_state,
                            ),
                            sample_turned_down=sample_turned_down,
                            runs_dir=run_dir,
                            run_id=f"repeat-{number}",
                            sample_seed=f"{run_id}-repeat-{number}",
                            options={"file": str(set_path), "deployment": deployment},
                            commit=commit,
                        )
                else:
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
            if result.stopped_by or judge_state.blocked:
                metadata["stopped_by"] = result.stopped_by or "max_cost"
                break
            metadata["completed_repeats"] = number
            calls.append([record.id for record in records if keeps(record, rule_filter)])
            costs.append(result.cost_gbp - (judge_state.cost if number == 1 else 0))
        metadata["model_call_ids"] = calls
        metadata["repeat_costs"] = costs
        metadata["tokens_in"] = tokens_in + judge_state.tokens_in
        metadata["tokens_out"] = tokens_out + judge_state.tokens_out
        metadata["cost_gbp"] = total_cost
        metadata["judge_cost_gbp"] = judge_state.cost
        metadata["assessor_cost_gbp"] = total_cost - judge_state.cost
        metadata["errors"] = errors + judge_state.errors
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
            assessor_cost_gbp=metadata["assessor_cost_gbp"],
            judge_cost_gbp=metadata["judge_cost_gbp"],
            stopped_by=metadata["stopped_by"],
        )
    (run_dir / "eval.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    write_report(run_dir, records, metadata)
    return run_dir


@dataclass
class _JudgeState:
    cost: float = 0.0
    assessor_cost: float = 0.0
    pending: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    errors: int = 0
    blocked: bool = False


@dataclass(frozen=True, slots=True)
class _CombinedPrice(Price):
    state: _JudgeState

    def cost(self, *, tokens_in: int, tokens_out: int) -> float:
        cost = Price.cost(self, tokens_in=tokens_in, tokens_out=tokens_out) + self.state.pending
        self.state.pending = 0.0
        return cost


class _JudgingAssessor:
    def __init__(
        self,
        assessor: Assessor,
        judge: Judge,
        price: Price,
        judge_price: Price,
        cap: float,
        state: _JudgeState,
        answers: IO[str],
    ) -> None:
        self.assessor = assessor
        self.judge = judge
        self.price = price
        self.judge_price = judge_price
        self.cap = cap
        self.state = state
        self.answers = answers

    def assess(self, record: TenderRecord) -> Assessment:
        assessment = self.assessor.assess(record)
        self.state.assessor_cost += self.price.cost(
            tokens_in=assessment.tokens_in, tokens_out=assessment.tokens_out
        )
        if assessment.output is None:
            return assessment
        if self.state.assessor_cost + self.state.cost >= self.cap:
            self.state.blocked = True
            return assessment
        result = self.judge.judge(record, assessment.output)
        cost = self.judge_price.cost(tokens_in=result.tokens_in, tokens_out=result.tokens_out)
        self.state.pending = cost
        self.state.cost += cost
        self.state.tokens_in += result.tokens_in
        self.state.tokens_out += result.tokens_out
        self.state.errors += result.output is None
        self.answers.write(
            json.dumps({"id": record.id, **(result.output or {}), "error": result.error}) + "\n"
        )
        self.answers.flush()
        return assessment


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
