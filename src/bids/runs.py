"""Read counts and costs from run logs without exposing notice content."""

import json
import math
import re
import sys
import tomllib
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime
from importlib.resources import files
from pathlib import Path
from typing import cast


@dataclass
class Run:
    run_id: str
    date: str = ""
    command: str = ""
    status: str = "unfinished"
    read: int = 0
    kept: int = 0
    assessed: int = 0
    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_gbp: float = 0.0
    stopped_by: str | None = None


_COUNTS = ("read", "kept", "assessed", "calls", "tokens_in", "tokens_out")


def _read_log(path: Path) -> tuple[Run, int]:
    run = Run(run_id=path.parent.name)
    bad = 0
    calls = 0
    try:
        with path.open("rb") as log:
            for line in log:
                try:
                    raw: object = json.loads(line.decode("utf-8"))
                    if not isinstance(raw, dict):
                        raise ValueError
                    entry = cast("dict[str, object]", raw)
                    updated = replace(run)
                    event = entry.get("event")
                    if event == "start":
                        command = entry.get("command")
                        timestamp = entry.get("time")
                        if (
                            not isinstance(command, str)
                            or command
                            not in (
                                "fetch",
                                "assess",
                                "eval",
                            )
                            or not isinstance(timestamp, str)
                        ):
                            raise ValueError
                        moment = datetime.fromisoformat(timestamp)
                        if moment.tzinfo is None:
                            raise ValueError
                        updated.date = moment.astimezone(UTC).date().isoformat()
                        updated.command = command
                    for field in _COUNTS:
                        value = entry.get(field)
                        if value is not None:
                            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                                raise ValueError
                            setattr(updated, field, value)
                    for source, field in (("releases_read", "read"), ("written", "kept")):
                        if source in entry:
                            value = entry[source]
                            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                                raise ValueError
                            setattr(updated, field, value)
                    if "cost_gbp" in entry:
                        cost = entry["cost_gbp"]
                        if (
                            isinstance(cost, bool)
                            or not isinstance(cost, int | float)
                            or not math.isfinite(cost)
                            or cost < 0
                        ):
                            raise ValueError
                        updated.cost_gbp = float(cost)
                    cap = entry.get("stopped_by")
                    if isinstance(cap, str) and cap in ("max_cost", "max_notices"):
                        updated.stopped_by = cap
                    if event == "end":
                        updated.status = "finished"
                    run = updated
                    if event == "call":
                        calls += 1
                except (UnicodeDecodeError, ValueError, TypeError, OverflowError):
                    bad += 1
    except OSError:
        bad += 1
    run.calls = max(run.calls, calls)
    return run, bad


def _target() -> float:
    text = files("bids.assess").joinpath("defaults.toml").read_text(encoding="utf-8")
    return float(tomllib.loads(text)["targets"]["cost_per_week_gbp"])


def report(runs_dir: Path, *, since: date | None, command: str | None, json_output: bool) -> int:
    """Print run rows and filtered command and ISO-week totals."""
    if not runs_dir.exists():
        if json_output:
            print(json.dumps({"type": "info", "message": "no runs yet"}))
        else:
            print("no runs yet")
        return 0

    runs: list[Run] = []
    bad = 0
    for path in sorted(runs_dir.glob("*/run.log")):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", path.parent.name):
            bad += 1
            continue
        run, skipped = _read_log(path)
        bad += skipped
        if run.command == "eval" and run.status == "unfinished":
            for nested in sorted(path.parent.glob("*/run.log")):
                repeat, skipped = _read_log(nested)
                bad += skipped
                if repeat.command == "assess":
                    for field in _COUNTS:
                        setattr(run, field, getattr(run, field) + getattr(repeat, field))
                    run.cost_gbp += repeat.cost_gbp
                    run.stopped_by = run.stopped_by or repeat.stopped_by
        if not run.command or not run.date:
            bad += 1
            continue
        if (since is None or run.date >= since.isoformat()) and (
            command is None or run.command == command
        ):
            runs.append(run)

    if bad:
        print(f"Warning: skipped {bad} unreadable log line(s) or log(s)", file=sys.stderr)

    commands: dict[str, float] = {}
    weeks: dict[str, tuple[float, float]] = {}
    for run in runs:
        commands[run.command] = commands.get(run.command, 0.0) + run.cost_gbp
        iso = date.fromisoformat(run.date).isocalendar()
        week = f"{iso.year}-W{iso.week:02d}"
        total, model = weeks.get(week, (0.0, 0.0))
        weeks[week] = (
            total + run.cost_gbp,
            model + (run.cost_gbp if run.command != "fetch" else 0),
        )
        if json_output:
            print(json.dumps({"type": "run", **asdict(run)}))
        else:
            print(
                f"{run.run_id} {run.date} {run.command} {run.status}: "
                f"{run.read} read, {run.kept} kept, {run.assessed} assessed, "
                f"{run.calls} calls, {run.tokens_in} tokens in, {run.tokens_out} out, "
                f"£{run.cost_gbp:.4f}, cap {run.stopped_by or 'none'}"
            )
    for name, cost in sorted(commands.items()):
        if json_output:
            print(json.dumps({"type": "command_total", "command": name, "cost_gbp": cost}))
        else:
            print(f"Total {name}: £{cost:.4f}")
    target = _target()
    for week, (total, model) in sorted(weeks.items()):
        if json_output:
            print(
                json.dumps(
                    {
                        "type": "week_total",
                        "week": week,
                        "cost_gbp": total,
                        "model_cost_gbp": model,
                        "cost_per_week_gbp": target,
                    }
                )
            )
        else:
            print(f"Week {week}: £{total:.4f}; model £{model:.4f} / £{target:.2f} target")
    return 0
