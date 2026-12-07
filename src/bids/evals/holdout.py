"""Record and count local hold-out evaluations."""

import json
from datetime import UTC, datetime
from pathlib import Path


def log_use(runs_dir: Path, *, run_id: str, commit: str, reason: str) -> None:
    entry = {
        "date": datetime.now(UTC).date().isoformat(),
        "run_id": run_id,
        "commit": commit,
        "reason": reason,
    }
    with (runs_dir / "holdout-log.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry) + "\n")


def use_count(runs_dir: Path) -> int:
    try:
        with (runs_dir / "holdout-log.jsonl").open(encoding="utf-8") as log:
            return sum(1 for line in log if line.strip())
    except FileNotFoundError:
        return 0
