"""Fetch a complete UK week and write it as a dataset."""

import json
import re
import sys
import time
from datetime import UTC, date, datetime, timedelta
from datetime import time as midnight
from pathlib import Path
from typing import IO
from zoneinfo import ZoneInfo

from bids.dataset.load import write_records
from bids.sources.find_a_tender import CallReport, FindATenderClient
from bids.sources.notices import records_for_week

_UK = ZoneInfo("Europe/London")


def _log(log: IO[str], event: str, **fields: object) -> None:
    log.write(json.dumps({"event": event, "time": datetime.now(UTC).isoformat(), **fields}) + "\n")
    log.flush()


def fetch_week(
    week: str,
    client: FindATenderClient,
    *,
    replace: bool,
    run_id: str,
    commit: str,
    runs_dir: Path = Path("runs"),
    weeks_dir: Path = Path("data/weeks"),
) -> int:
    """Fetch, map and atomically write a finished week, logging each call."""
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True)
    calls = 0
    started = time.monotonic()
    with (run_dir / "run.log").open("w", encoding="utf-8") as log:
        _log(
            log,
            "start",
            run_id=run_id,
            command="fetch",
            options={"week": week, "replace": replace},
            commit=commit,
        )

        def report(call: CallReport) -> None:
            nonlocal calls
            calls += 1
            _log(
                log,
                "call",
                run_id=run_id,
                target=call.target,
                status=call.status,
                wait_seconds=call.wait_seconds,
            )

        previous_report = client.report
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", week):
                raise ValueError("week must be a date in YYYY-MM-DD format")
            try:
                monday = date.fromisoformat(week)
            except ValueError:
                raise ValueError("week must be a valid date in YYYY-MM-DD format") from None
            if monday.weekday() != 0:
                raise ValueError("week must start on a Monday")
            if monday > date.max - timedelta(days=7):
                raise ValueError("week has not finished in UK time")
            end_date = monday + timedelta(days=7)
            start = datetime.combine(monday, midnight.min, tzinfo=_UK)
            end = datetime.combine(end_date, midnight.min, tzinfo=_UK)
            if datetime.now(UTC) < end.astimezone(UTC):
                raise ValueError("week has not finished in UK time")
            path = weeks_dir / f"{week}.jsonl"
            existed = path.exists()
            if existed and not replace:
                raise ValueError("week file already exists; use --replace to replace it")
            client.report = report
            releases = client.fetch_week(start.astimezone(UTC), end.astimezone(UTC))
            result = records_for_week(releases, monday)
            write_records(path, result.records)
            counts = result.counts
            elapsed = time.monotonic() - started
            _log(
                log,
                "end",
                run_id=run_id,
                calls=calls,
                seconds=elapsed,
                releases_read=counts.releases_read,
                kept_by_type=counts.kept_by_type,
                dropped_by_type=counts.dropped_by_type,
                outside_week=counts.outside_week,
                merged=counts.merged,
                written=counts.records,
            )
        except Exception as error:
            _log(
                log,
                "failed",
                run_id=run_id,
                calls=calls,
                seconds=time.monotonic() - started,
                error=repr(error),
            )
            if calls == 0 and isinstance(error, ValueError):
                print(f"bids fetch: {error}", file=sys.stderr)
            else:
                print(
                    f"bids fetch: run {run_id} failed ({type(error).__name__}); "
                    f"the full error is in {run_dir / 'run.log'}",
                    file=sys.stderr,
                )
            return 1
        finally:
            client.report = previous_report
    if existed:
        print("Warning: earlier runs on this week may no longer rescore or compare.")
    print(
        f"Run {run_id}: {calls} calls, {elapsed:.2f} seconds, "
        f"{counts.releases_read} releases read, "
        f"kept by type {json.dumps(counts.kept_by_type, sort_keys=True)}, "
        f"dropped by type {json.dumps(counts.dropped_by_type, sort_keys=True)}, "
        f"{counts.outside_week} outside the week, {counts.merged} merged, "
        f"{counts.records} written"
    )
    return 0
