"""One assess run: rule filter, assessor, caps, and the run's folder (records 0003, 0005).

A run writes `runs/<run-id>/verdicts.jsonl`, one line per notice it reached,
and `runs/<run-id>/run.log`, JSON lines with the run's facts. Neither the log
nor this module prints tender text or any credential.
"""

import csv
import json
import random
import secrets
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Literal

from bids.assess.assessor import Assessment, Assessor
from bids.assess.config import Caps, Price, RuleFilterSettings
from bids.assess.rule_filter import REASON, keeps
from bids.dataset.labels import spreadsheet_safe
from bids.dataset.record import TenderRecord

Cap = Literal["max_notices", "max_cost"]

# Every key a run.log entry may hold (record 0005). Nothing else is logged.
RUN_LOG_KEYS = frozenset(
    {
        "event",
        "time",
        "run_id",
        "command",
        "options",
        "commit",
        "notice_id",
        "error",
        "read",
        "kept",
        "assessed",
        "errors",
        "tokens_in",
        "tokens_out",
        "cost_gbp",
        "stopped_by",
    }
)


@dataclass(frozen=True, slots=True)
class RunResult:
    run_id: str
    run_dir: Path
    read: int
    kept: int
    assessed: int
    errors: int
    tokens_in: int
    tokens_out: int
    cost_gbp: float
    stopped_by: Cap | None


def new_run_id(now: datetime | None = None) -> str:
    """A run id that sorts by time (UTC), with a short random suffix."""
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    return f"{moment:%Y%m%dT%H%M%SZ}-{secrets.token_hex(2)}"


def run_assess(
    records: Iterable[TenderRecord],
    assessor: Assessor,
    *,
    caps: Caps,
    rule_filter: RuleFilterSettings,
    price: Price,
    runs_dir: Path,
    run_id: str,
    sample_turned_down: int,
    sample_seed: str | None = None,
    options: Mapping[str, object],
    commit: str,
) -> RunResult:
    """Assess notices in order until they run out or a cap is reached.

    A notice the rule filter drops gets verdict No without a model call. The
    caps are checked before each model call, so the spend cap can be passed by
    at most one notice's cost.
    """
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True)
    tally = _Tally()
    stopped_by: Cap | None = None
    with (
        (run_dir / "verdicts.jsonl").open("w", encoding="utf-8") as verdicts,
        (run_dir / "to-label.csv").open("w+", encoding="utf-8-sig", newline="") as label_file,
        (run_dir / "run.log").open("w", encoding="utf-8") as log,
    ):
        labels = csv.writer(label_file)
        labels.writerow(
            [
                "id",
                "title",
                "buyer",
                "url",
                "verdict",
                "score",
                "reasons",
                "label",
                "label_reason",
                "label_group",
                "labeller",
                "sample",
            ]
        )
        _log(
            log,
            event="start",
            run_id=run_id,
            command="assess",
            options=dict(options),
            commit=commit,
        )
        for record in records:
            if not keeps(record, rule_filter):
                tally.read += 1
                _write(verdicts, record.id, "No", 0, [REASON])
                labels.writerow(
                    [
                        spreadsheet_safe(record.id),
                        spreadsheet_safe(record.title),
                        spreadsheet_safe(record.buyer or ""),
                        spreadsheet_safe(record.url or ""),
                        "No",
                        0,
                        spreadsheet_safe(REASON),
                        "",
                        "",
                        "",
                        "",
                        "",
                    ]
                )
                continue
            stopped_by = _cap_reached(tally, caps)
            if stopped_by:
                break
            tally.read += 1
            tally.kept += 1
            try:
                assessment = assessor.assess(record)
            except Exception as error:
                # Record 0005: any other failure ends the run; the full error goes here.
                _log(log, event="failed", run_id=run_id, notice_id=record.id, error=repr(error))
                raise
            tally.add(assessment, price)
            if assessment.output is None:
                error = assessment.error or "no output"
                _write(verdicts, record.id, "error", None, [error])
                labels.writerow(
                    [
                        spreadsheet_safe(record.id),
                        spreadsheet_safe(record.title),
                        spreadsheet_safe(record.buyer or ""),
                        spreadsheet_safe(record.url or ""),
                        "error",
                        None,
                        spreadsheet_safe(error),
                        "",
                        "",
                        "",
                        "",
                        "",
                    ]
                )
                _log(log, event="notice_error", run_id=run_id, notice_id=record.id, error=error)
            else:
                output = assessment.output
                _write(verdicts, record.id, output.verdict, output.score, output.reasons)
                labels.writerow(
                    [
                        spreadsheet_safe(record.id),
                        spreadsheet_safe(record.title),
                        spreadsheet_safe(record.buyer or ""),
                        spreadsheet_safe(record.url or ""),
                        output.verdict,
                        output.score,
                        spreadsheet_safe("\n".join(output.reasons)),
                        "",
                        "",
                        "",
                        "",
                        "",
                    ]
                )
        _mark_sample(
            label_file, run_id if sample_seed is None else sample_seed, sample_turned_down
        )
        _log(
            log,
            event="end",
            run_id=run_id,
            read=tally.read,
            kept=tally.kept,
            assessed=tally.assessed,
            errors=tally.errors,
            tokens_in=tally.tokens_in,
            tokens_out=tally.tokens_out,
            cost_gbp=tally.cost_gbp,
            stopped_by=stopped_by,
        )
    return RunResult(
        run_id=run_id,
        run_dir=run_dir,
        read=tally.read,
        kept=tally.kept,
        assessed=tally.assessed,
        errors=tally.errors,
        tokens_in=tally.tokens_in,
        tokens_out=tally.tokens_out,
        cost_gbp=tally.cost_gbp,
        stopped_by=stopped_by,
    )


def _mark_sample(label_file: IO[str], seed: str, size: int) -> None:
    label_file.seek(0)
    rows = list(csv.reader(label_file))
    verdict_column = rows[0].index("verdict")
    turned_down = [index for index, row in enumerate(rows[1:], 1) if row[verdict_column] == "No"]
    # Sampling must be reproducible, not cryptographically unpredictable.
    for index in random.Random(seed).sample(turned_down, min(size, len(turned_down))):  # noqa: S311
        rows[index][-1] = "yes"
    label_file.seek(0)
    csv.writer(label_file).writerows(rows)
    label_file.truncate()


def _cap_reached(tally: "_Tally", caps: Caps) -> Cap | None:
    if tally.assessed >= caps.max_notices:
        return "max_notices"
    if tally.cost_gbp >= caps.max_cost_gbp:
        return "max_cost"
    return None


class _Tally:
    def __init__(self) -> None:
        self.read = 0
        self.kept = 0
        self.assessed = 0
        self.errors = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self.cost_gbp = 0.0

    def add(self, assessment: Assessment, price: Price) -> None:
        self.assessed += 1
        self.errors += assessment.output is None
        self.tokens_in += assessment.tokens_in
        self.tokens_out += assessment.tokens_out
        self.cost_gbp += price.cost(
            tokens_in=assessment.tokens_in, tokens_out=assessment.tokens_out
        )


def _write(
    verdicts: IO[str], notice_id: str, verdict: str, score: int | None, reasons: list[str]
) -> None:
    line = {"id": notice_id, "verdict": verdict, "score": score, "reasons": reasons}
    verdicts.write(json.dumps(line) + "\n")


def _log(log: IO[str], **entry: object) -> None:
    unknown = set(entry) - RUN_LOG_KEYS
    if unknown:
        raise ValueError(f"run.log does not take {sorted(unknown)}")
    stamped = {"event": entry.pop("event"), "time": datetime.now(UTC).isoformat(), **entry}
    log.write(json.dumps(stamped) + "\n")
    log.flush()
