"""Render the local evaluation report from completed repeats and current labels."""

import json
import tomllib
from importlib.resources import files
from pathlib import Path
from typing import cast

from bids.dataset.record import TenderRecord
from bids.evals import measures
from bids.evals.holdout import use_count


def read_repeats(run_dir: Path, metadata: dict[str, object]) -> measures.Repeats:
    """Read only the completed repeats of a run."""
    finished = int(cast(int, metadata["completed_repeats"]))
    return [
        [
            json.loads(line)
            for line in (run_dir / f"repeat-{number}" / "verdicts.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        for number in range(1, finished + 1)
    ]


def score_run(
    records: list[TenderRecord], repeats: measures.Repeats, metadata: dict[str, object]
) -> dict[str, measures.Result]:
    """Score the same notices and completed repeats for reports and comparisons."""
    notices: measures.Rows = [
        {"id": record.id, "label": record.label, "label_group": record.label_group}
        for record in records
    ]
    return {
        "Recall on Yes": measures.recall_on_yes(notices=notices, repeats=repeats),
        "Yes to wrong asks": measures.yes_to_wrong_asks(notices=notices, repeats=repeats),
        "Agreement": measures.agreement(notices=notices, repeats=repeats),
        "Stability": measures.stability(notices=notices, repeats=repeats),
        "Cost per week": measures.cost_per_week(
            notices=notices,
            repeats=repeats,
            cost_gbp=sum(cast(list[float], metadata["repeat_costs"])),
            model_call_ids=cast(list[list[str]], metadata["model_call_ids"]),
            weeks_set=Path(cast(str, metadata["set_path"])).parent.parts[-2:] == ("data", "weeks"),
        ),
    }


def write_report(run_dir: Path, records: list[TenderRecord], metadata: dict[str, object]) -> None:
    targets = tomllib.loads(
        files("bids.assess").joinpath("defaults.toml").read_text(encoding="utf-8")
    )["targets"]
    finished = int(cast(int, metadata["completed_repeats"]))
    repeats = read_repeats(run_dir, metadata)
    lines = [
        "# Evaluation report",
        "",
        f"Finished repeats: {finished} of {metadata['requested_repeats']}",
        f"Hold-out uses: {use_count(run_dir.parent)}",
    ]
    stopped = metadata["stopped_by"]
    if stopped:
        lines.append(
            f"Stopped by --{str(stopped).replace('_', '-')} in unfinished repeat {finished + 1}."
        )
    lines.extend(
        [
            f"Total cost: £{float(cast(float, metadata['cost_gbp'])):.4f}; "
            f"{metadata['tokens_in']} tokens in, {metadata['tokens_out']} tokens out; "
            f"{metadata['errors']} errors.",
            "",
        ]
    )
    if metadata.get("judge_deployment"):
        lines.extend(
            [
                f"Assessor cost: £{float(cast(float, metadata['assessor_cost_gbp'])):.4f}; "
                f"judge cost: £{float(cast(float, metadata['judge_cost_gbp'])):.4f}.",
                f"Judge deployment: {metadata['judge_deployment']}",
                "",
                "## LLM judge",
                "",
            ]
        )
        judge_file = run_dir / "judge.jsonl"
        answers: list[dict[str, object]] = (
            [json.loads(line) for line in judge_file.read_text(encoding="utf-8").splitlines()]
            if judge_file.exists()
            else []
        )
        for question in ("grounded", "matches"):
            results = [
                cast(dict[str, object], answer[question])
                for answer in answers
                if isinstance(answer.get(question), dict)
            ]
            count = len(results)
            rate = (
                f"{sum(result['pass'] is True for result in results) / count:.1%}"
                if count
                else "no notices"
            )
            lines.append(f"- {question.title()}: {rate} ({count} notices; uncalibrated)")
        lines.extend(["", "## Code measures", ""])
    if not finished:
        lines.extend(["Not scored: no repeat finished.", "Stability: not measured."])
    else:
        scores = score_run(records, repeats, metadata)
        results = [
            (
                "Recall on Yes",
                scores["Recall on Yes"],
                f"at least {targets['recall_on_yes']:.0%}",
            ),
            (
                "Yes to wrong asks",
                scores["Yes to wrong asks"],
                f"at most {targets['yes_to_wrong_asks']:.0%}",
            ),
            (
                "Agreement",
                scores["Agreement"],
                f"at least {targets['agreement']:.0%}",
            ),
            (
                "Stability",
                scores["Stability"],
                f"at least {targets['stability']:.0%}",
            ),
            (
                "Cost per week",
                scores["Cost per week"],
                f"under £{targets['cost_per_week_gbp']:g}",
            ),
        ]
        for name, result, target in results:
            value = result["value"]
            formatted = (
                (f"£{value:.4f}" if name == "Cost per week" else f"{value:.1%}")
                if isinstance(value, float)
                else str(value)
            )
            line = (
                f"- {name}: {formatted} (target {target}; "
                f"{result['labelled']} labelled, {result['count']} notices)"
            )
            if "surfaced" in result:
                surfaced = result["surfaced"]
                line += (
                    f"; surfaced: {surfaced:.1%}"
                    if isinstance(surfaced, float)
                    else f"; surfaced: {surfaced}"
                )
            lines.append(line)
        lines.extend(["", "## Disagreements", ""])
        by_id = {record.id: record for record in records}
        for number, repeat in enumerate(repeats, 1):
            for row in repeat:
                record = by_id[cast(str, row["id"])]
                label = "Yes" if record.label == "Fit but not bid" else record.label
                if label is not None and row["verdict"] != label:
                    points = (
                        cast(list[str], row["reasons"])
                        if "reasons" in row
                        else [
                            f"{category.title()}: {point}"
                            for category in ("fit", "uncertain", "against")
                            for point in cast(list[str], row[category])
                        ]
                    )
                    reasons = "; ".join(points)
                    lines.append(
                        f"- Repeat {number}: {record.title} — label: {record.label}; "
                        f"verdict: {row['verdict']}; reasons: {reasons}"
                    )
    (run_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
