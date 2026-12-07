"""The `bids` command. It parses arguments and calls the packages (record 0002).

The console shows run ids, counts, cost and errors, never tender text or a
credential (record 0005).
"""

import argparse
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from bids.assess.assessor import Assessor
from bids.assess.config import Caps, ConfigError, Settings, load_settings
from bids.assess.foundry import FoundryAssessor, deployment_from_environment
from bids.assess.run import RunResult, new_run_id, run_assess
from bids.dataset.load import DatasetError, load_records

AssessorFactory = Callable[[str], Assessor]


def main(
    argv: Sequence[str] | None = None,
    *,
    assessor_factory: AssessorFactory | None = None,
    settings: Settings | None = None,
) -> int:
    """Run `bids`; returns the exit code. Tests pass a fake assessor and settings."""
    args = _parser().parse_args(argv)
    try:
        return _assess(args, assessor_factory, settings or load_settings())
    except (ConfigError, DatasetError) as error:
        print(f"bids assess: {error}", file=sys.stderr)
        return 1


def _assess(
    args: argparse.Namespace, assessor_factory: AssessorFactory | None, settings: Settings
) -> int:
    file = Path(args.file)
    records = load_records(file)
    profile_path = Path(args.profile)
    if not profile_path.is_file():
        raise ConfigError(f"no team profile at {args.profile}: write it there (data/README.md)")
    profile = profile_path.read_text(encoding="utf-8")
    deployment = deployment_from_environment()
    price = settings.price_for(deployment)
    caps = Caps(
        max_notices=args.max_notices if args.max_notices is not None else settings.caps.max_notices,
        max_cost_gbp=args.max_cost if args.max_cost is not None else settings.caps.max_cost_gbp,
    )
    make_assessor: AssessorFactory = assessor_factory or _foundry_assessor
    assessor = make_assessor(profile)
    run_id = new_run_id()
    runs_dir = Path(args.runs_dir)
    try:
        result = run_assess(
            records,
            assessor,
            caps=caps,
            rule_filter=settings.rule_filter,
            price=price,
            runs_dir=runs_dir,
            run_id=run_id,
            options={
                "file": str(file),
                "max_notices": caps.max_notices,
                "max_cost_gbp": caps.max_cost_gbp,
                "deployment": deployment,
            },
            commit=_commit(),
        )
    except Exception as error:
        print(
            f"bids assess: run {run_id} failed ({type(error).__name__}); "
            f"the full error is in {runs_dir / run_id / 'run.log'}",
            file=sys.stderr,
        )
        return 1
    _report(result, caps)
    return 0


def _foundry_assessor(profile: str) -> Assessor:
    return FoundryAssessor.from_environment(profile=profile)


def _report(result: RunResult, caps: Caps) -> None:
    print(
        f"Run {result.run_id}: {result.read} read, {result.kept} kept by the rule filter, "
        f"{result.assessed} assessed, {result.errors} errors; "
        f"{result.tokens_in} tokens in, {result.tokens_out} out; cost £{result.cost_gbp:.4f}"
    )
    if result.stopped_by == "max_notices":
        print(f"Stopped by --max-notices ({caps.max_notices}): later notices were not read")
    elif result.stopped_by == "max_cost":
        print(f"Stopped by --max-cost (£{caps.max_cost_gbp:.2f}): later notices were not read")
    print(f"Verdicts: {result.run_dir / 'verdicts.jsonl'}")


def _commit() -> str:
    git = shutil.which("git")
    if git is None:
        return "unknown"
    result = subprocess.run(  # noqa: S603 -- fixed arguments, no shell
        [git, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False
    )
    return result.stdout.strip() or "unknown"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bids", description="Scan tender notices.")
    commands = parser.add_subparsers(dest="command", required=True)
    assess = commands.add_parser("assess", help="Assess a JSONL file of notices.")
    assess.add_argument("file", help="a JSONL set, such as data/weeks/2026-11-30.jsonl")
    assess.add_argument("--max-notices", type=int, help="notices sent to the model (cap)")
    assess.add_argument("--max-cost", type=float, help="model spend in pounds (cap)")
    assess.add_argument("--profile", default="data/profile.md", help="the team profile")
    assess.add_argument("--runs-dir", default="runs", help="where run folders go")
    return parser
