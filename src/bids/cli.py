"""The `bids` command. It parses arguments and calls the packages (record 0002).

The console shows run ids, counts, cost and errors, never tender text or a
credential (record 0005).
"""

import argparse
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

from bids.assess.assessor import Assessor
from bids.assess.config import (
    Caps,
    ConfigError,
    Settings,
    judge_deployment_from_environment,
    load_settings,
)
from bids.assess.foundry import FoundryAssessor, deployment_from_environment
from bids.assess.run import RunResult, new_run_id, run_assess
from bids.dataset.check import check_sets
from bids.dataset.labels import import_labels
from bids.dataset.load import DatasetError, load_records
from bids.dataset.split import split_sets
from bids.evals.compare import compare_runs
from bids.evals.judge import FoundryJudge, Judge
from bids.evals.runner import rescore, run_eval
from bids.runs import report as report_runs
from bids.sources.fetch import fetch_notices, fetch_week
from bids.sources.find_a_tender import FindATenderClient
from bids.sources.http import UrllibHttpClient

AssessorFactory = Callable[[str], Assessor]
JudgeFactory = Callable[[str], Judge]


def main(
    argv: Sequence[str] | None = None,
    *,
    assessor_factory: AssessorFactory | None = None,
    settings: Settings | None = None,
    fetch_client: FindATenderClient | None = None,
    judge_factory: JudgeFactory | None = None,
) -> int:
    """Run `bids`; returns the exit code. Tests pass a fake assessor and settings."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "label":
            return _label(args)
        if args.command == "set":
            if args.set_command == "check":
                check_sets(Path("data"), args.name)
            else:
                split_sets(Path("data"), seed=(settings or load_settings()).split_seed)
            return 0
        if args.command == "runs":
            since = date.fromisoformat(args.since) if args.since else None
            return report_runs(
                Path(args.runs_dir), since=since, command=args.run_command, json_output=args.json
            )
        if args.command == "eval":
            return _eval(args, assessor_factory, settings or load_settings(), judge_factory)
        if args.command == "fetch":
            fetch_settings = (settings or load_settings()).fetch
            client = fetch_client or FindATenderClient(
                UrllibHttpClient(),
                pace_seconds=fetch_settings.pace_seconds,
                window_hours=fetch_settings.window_hours,
                retries=fetch_settings.retries,
                retry_wait_seconds=fetch_settings.retry_wait_seconds,
                rate_limit_wait_seconds=fetch_settings.rate_limit_wait_seconds,
            )
            if args.notice is not None:
                return fetch_notices(
                    args.notice, client, replace=args.replace, run_id=new_run_id(), commit=_commit()
                )
            return fetch_week(
                args.week, client, replace=args.replace, run_id=new_run_id(), commit=_commit()
            )
        return _assess(args, assessor_factory, settings or load_settings())
    except (ConfigError, DatasetError, OSError, ValueError) as error:
        print(f"bids {args.command}: {error}", file=sys.stderr)
        return 1


def _label(args: argparse.Namespace) -> int:
    if not (args.set.isascii() and args.set.isidentifier()):
        raise ConfigError("set must be a simple name")
    result = import_labels(
        Path(args.csv),
        Path(args.source),
        Path("data") / f"{args.set}.jsonl",
        labeller=args.labeller,
        replace_existing=args.replace,
    )
    print(
        f"{result.added} added, {result.unchanged} unchanged, {result.replaced} replaced, "
        f"{len(result.conflicts)} conflicts"
    )
    for notice_id in result.conflicts:
        print(f"Conflict id: {notice_id!r}")
    return 0


def _eval(
    args: argparse.Namespace,
    assessor_factory: AssessorFactory | None,
    settings: Settings,
    judge_factory: JudgeFactory | None,
) -> int:
    if args.final is not None and args.set != "holdout":
        raise ConfigError("--final is only for the hold-out set")
    if args.compare:
        compare_runs(Path(args.compare[0]), Path(args.compare[1]))
        return 0
    if args.score:
        rescore(Path(args.score))
        print(f"Report: {Path(args.score) / 'report.md'}")
        return 0
    if args.set == "holdout" and (args.final is None or not args.final.strip()):
        raise ConfigError("the hold-out set requires --final with a non-blank reason")
    if not _valid_set(args.set):
        raise ConfigError("set must be a simple name or weeks/YYYY-MM-DD")
    if args.repeats < 1:
        raise ConfigError("--repeats must be at least 1")
    file = Path("data") / f"{args.set}.jsonl"
    records = load_records(file)
    profile_path = Path(args.profile)
    if not profile_path.is_file():
        raise ConfigError(f"no team profile at {args.profile}: write it there (data/README.md)")
    profile = profile_path.read_text(encoding="utf-8")
    deployment = deployment_from_environment()
    price = settings.price_for(deployment)
    judge_deployment = None
    judge_price = None
    if not args.no_judge:
        judge_deployment = judge_deployment_from_environment()
        if judge_deployment == deployment:
            raise ConfigError("judge deployment must differ from the assessor deployment")
        judge_price = settings.price_for(judge_deployment)
    caps = Caps(
        max_notices=args.max_notices if args.max_notices is not None else settings.caps.max_notices,
        max_cost_gbp=args.max_cost if args.max_cost is not None else settings.caps.max_cost_gbp,
    )
    run_id = new_run_id()
    runs_dir = Path(args.runs_dir)
    try:
        run_dir = run_eval(
            records,
            (assessor_factory or _foundry_assessor)(profile),
            set_path=file,
            repeats=args.repeats,
            caps=caps,
            rule_filter=settings.rule_filter,
            price=price,
            sample_turned_down=settings.sample_turned_down,
            runs_dir=runs_dir,
            run_id=run_id,
            deployment=deployment,
            commit=_commit(),
            final_reason=args.final,
            judge=(judge_factory or FoundryJudge.from_environment)(judge_deployment)
            if judge_deployment
            else None,
            judge_price=judge_price,
            judge_deployment=judge_deployment,
        )
    except Exception as error:
        print(
            f"bids eval: run {run_id} failed ({type(error).__name__}); "
            f"the full error is in {runs_dir / run_id / 'run.log'}",
            file=sys.stderr,
        )
        return 1
    import json

    metadata = json.loads((run_dir / "eval.json").read_text(encoding="utf-8"))
    if metadata["stopped_by"]:
        print(f"Stopped by --{metadata['stopped_by'].replace('_', '-')}")
    print(f"Run {run_id}; Report: {run_dir / 'report.md'}")
    return 0


def _valid_set(name: str) -> bool:
    if name.isascii() and name.isidentifier():
        return True
    if not re.fullmatch(r"weeks/[0-9]{4}-[0-9]{2}-[0-9]{2}", name):
        return False
    try:
        date.fromisoformat(name.removeprefix("weeks/"))
    except ValueError:
        return False
    return True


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
            sample_turned_down=settings.sample_turned_down,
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
    dataset = commands.add_parser("set", help="Manage datasets.")
    set_commands = dataset.add_subparsers(dest="set_command", required=True)
    set_commands.add_parser("split", help="Split golden and traps into dev and hold-out.")
    check = set_commands.add_parser("check", help="Check label rules, split freshness and counts.")
    check.add_argument(
        "name", nargs="?", help="set name; defaults to golden, traps, dev and holdout"
    )
    runs = commands.add_parser("runs", help="Summarise run counts and costs.")
    runs.add_argument("--since", help="include runs from this UTC date (YYYY-MM-DD)")
    runs.add_argument("--command", dest="run_command", choices=("fetch", "assess", "eval"))
    runs.add_argument("--json", action="store_true", help="output JSON lines")
    runs.add_argument("--runs-dir", default="runs", help="where run folders are")
    fetch = commands.add_parser("fetch", help="Fetch a finished week or individual notices.")
    source = fetch.add_mutually_exclusive_group(required=True)
    source.add_argument("--week", help="Monday of the finished UK week (YYYY-MM-DD)")
    source.add_argument("--notice", nargs="+", help="Find a Tender notice links or ids")
    fetch.add_argument("--replace", action="store_true", help="replace existing dataset files")
    assess = commands.add_parser("assess", help="Assess a JSONL file of notices.")
    assess.add_argument("file", help="a JSONL set, such as data/weeks/2026-11-30.jsonl")
    assess.add_argument("--max-notices", type=int, help="notices sent to the model (cap)")
    assess.add_argument("--max-cost", type=float, help="model spend in pounds (cap)")
    assess.add_argument("--profile", default="data/profile.md", help="the team profile")
    assess.add_argument("--runs-dir", default="runs", help="where run folders go")
    evaluate = commands.add_parser("eval", help="Evaluate a set or rescore an existing run.")
    source = evaluate.add_mutually_exclusive_group(required=True)
    source.add_argument("--set", help="set name in data/")
    source.add_argument("--score", help="existing evaluation run folder")
    source.add_argument("--compare", nargs=2, metavar=("RUN_A", "RUN_B"), help="compare two runs")
    evaluate.add_argument("--repeats", type=int, default=3, help="number of repeats (default 3)")
    evaluate.add_argument("--final", help="reason for a final hold-out evaluation")
    evaluate.add_argument("--max-notices", type=int, help="notices sent to the model (cap)")
    evaluate.add_argument("--max-cost", type=float, help="model spend in pounds (cap)")
    evaluate.add_argument("--no-judge", action="store_true", help="skip the LLM judge")
    evaluate.add_argument("--profile", default="data/profile.md", help="the team profile")
    evaluate.add_argument("--runs-dir", default="runs", help="where run folders go")
    label = commands.add_parser("label", help="Import labels into a set.")
    label_commands = label.add_subparsers(dest="label_command", required=True)
    label_import = label_commands.add_parser("import", help="Import a labelled CSV.")
    label_import.add_argument("csv", help="the labelled CSV")
    label_import.add_argument("--from", dest="source", required=True, help="source JSONL set")
    label_import.add_argument("--set", required=True, help="destination set name in data/")
    label_import.add_argument("--labeller", help="default labeller")
    label_import.add_argument("--replace", action="store_true", help="replace conflicting labels")
    return parser
