"""Run-level code evaluators for record 0009.

Each evaluator accepts one JSON-serializable run: dataset notices with ``id``,
``label`` and optional ``label_group``, and a list of repeats containing
verdict objects from verdicts.jsonl. Pass the whole run as one row to Azure's
``evaluate()``; its ordinary row averaging cannot calculate these measures.

``count`` is the number of distinct notices in the measure's base, ``labelled``
is the number of labelled notices in that base, and ``unlabelled`` counts
distinct assessed notices without a label. ``errors`` counts error verdicts
across repeats. Every repeat must contain a verdict for every notice; an
incomplete run raises ValueError instead of scoring a partial set.
"""

from collections.abc import Callable

from bids.dataset.record import LABEL_GROUPS, LABELS

Rows = list[dict[str, object]]
Repeats = list[Rows]
Result = dict[str, float | int | str]

_VERDICTS = frozenset({"Yes", "Maybe", "No", "error"})


def _run(
    notices: Rows, repeats: Repeats
) -> tuple[dict[str, dict[str, object]], list[dict[str, str]], set[str]]:
    by_id: dict[str, dict[str, object]] = {}
    for notice in notices:
        notice_id = notice.get("id")
        if not isinstance(notice_id, str) or not notice_id or notice_id in by_id:
            raise ValueError("notices must have unique non-empty ids")
        label = notice.get("label")
        group = notice.get("label_group")
        if label is not None and label not in LABELS:
            raise ValueError("invalid label")
        if group is not None and group not in LABEL_GROUPS:
            raise ValueError("invalid label group")
        by_id[notice_id] = notice

    assessed: set[str] = set()
    verdicts: list[dict[str, str]] = []
    for repeat_number, repeat in enumerate(repeats, start=1):
        answers: dict[str, str] = {}
        for row in repeat:
            notice_id, verdict = row.get("id"), row.get("verdict")
            if not isinstance(notice_id, str) or notice_id not in by_id or notice_id in answers:
                raise ValueError("verdicts must have unique ids matching notices in each repeat")
            if not isinstance(verdict, str) or verdict not in _VERDICTS:
                raise ValueError("invalid verdict")
            answers[notice_id] = verdict
            assessed.add(notice_id)
        missing = sorted(by_id.keys() - answers.keys())
        if missing:
            raise ValueError(f"repeat {repeat_number} missing verdicts for notice IDs: {missing}")
        verdicts.append(answers)
    return by_id, verdicts, assessed


def _counts(notices: dict[str, dict[str, object]], assessed: set[str]) -> tuple[int, int]:
    labelled = sum(notices[notice_id].get("label") is not None for notice_id in assessed)
    return labelled, len(assessed) - labelled


def _label_score(notice: dict[str, object]) -> object:
    label = notice.get("label")
    return "Yes" if label == "Fit but not bid" else label


def _errors(verdicts: list[dict[str, str]]) -> int:
    return sum(verdict == "error" for repeat in verdicts for verdict in repeat.values())


def _quality(
    notices: Rows,
    repeats: Repeats,
    eligible: Callable[[dict[str, object]], bool],
    matches: Callable[[dict[str, object], str], bool],
    *,
    surfaced: bool = False,
) -> Result:
    by_id, verdicts, assessed = _run(notices, repeats)
    base = {notice_id for notice_id in assessed if eligible(by_id[notice_id])}
    _, unlabelled = _counts(by_id, assessed)
    scores: list[float] = []
    surfaced_scores: list[float] = []
    for repeat in verdicts:
        ids = base.intersection(repeat)
        if ids:
            scores.append(sum(matches(by_id[i], repeat[i]) for i in ids) / len(ids))
            if surfaced:
                surfaced_scores.append(sum(repeat[i] in ("Yes", "Maybe") for i in ids) / len(ids))
    result: Result = {
        "value": sum(scores) / len(scores) if scores else "no labelled notices",
        "count": len(base),
        "labelled": len(base),
        "unlabelled": unlabelled,
        "errors": _errors(verdicts),
    }
    if surfaced:
        result["surfaced"] = (
            sum(surfaced_scores) / len(surfaced_scores)
            if surfaced_scores
            else "no labelled notices"
        )
    return result


def recall_on_yes(*, notices: Rows, repeats: Repeats) -> Result:
    """Share of Yes-labelled notices judged Yes, averaged across repeats."""
    return _quality(
        notices,
        repeats,
        lambda n: _label_score(n) == "Yes",
        lambda _n, v: v == "Yes",
        surfaced=True,
    )


def yes_to_wrong_asks(*, notices: Rows, repeats: Repeats) -> Result:
    """Share of labelled wrong asks judged Yes, averaged across repeats."""
    return _quality(
        notices,
        repeats,
        lambda n: n.get("label") is not None and n.get("label_group") == "wrong-ask",
        lambda _n, v: v == "Yes",
        surfaced=True,
    )


def agreement(*, notices: Rows, repeats: Repeats) -> Result:
    """Share of labelled notices agreeing with the mapped label."""
    return _quality(
        notices, repeats, lambda n: n.get("label") is not None, lambda n, v: _label_score(n) == v
    )


def stability(*, notices: Rows, repeats: Repeats) -> Result:
    """Share of assessed notices with the same non-error verdict in every repeat."""
    by_id, verdicts, assessed = _run(notices, repeats)
    labelled, unlabelled = _counts(by_id, assessed)
    value: float | str
    if len(repeats) < 3:
        value = "not measured"
    elif not assessed:
        value = "no notices"
    else:
        stable = sum(
            all(repeat.get(i) == verdicts[0].get(i) for repeat in verdicts)
            and verdicts[0].get(i) not in (None, "error")
            for i in assessed
        )
        value = stable / len(assessed)
    return {
        "value": value,
        "count": len(assessed),
        "labelled": labelled,
        "unlabelled": unlabelled,
        "errors": _errors(verdicts),
    }


def cost_per_week(
    *,
    notices: Rows,
    repeats: Repeats,
    cost_gbp: float,
    model_call_ids: list[list[str]],
    weekly_model_notices: int = 106,
    weeks_set: bool = False,
) -> Result:
    """Estimate assessor cost in GBP; cost and call IDs exclude the judge.

    Call IDs are grouped by repeat and identify notices that reached the model.
    """
    by_id, verdicts, assessed = _run(notices, repeats)
    if len(model_call_ids) != len(verdicts):
        raise ValueError("model call IDs must be supplied for each repeat")
    model_notices: set[str] = set()
    model_calls = 0
    for ids, repeat in zip(model_call_ids, verdicts, strict=True):
        if len(set(ids)) != len(ids) or not set(ids).issubset(repeat):
            raise ValueError("model call IDs must be unique and assessed in their repeat")
        model_notices.update(ids)
        model_calls += len(ids)
    labelled, _ = _counts(by_id, model_notices)
    _, unlabelled = _counts(by_id, assessed)
    if cost_gbp < 0 or weekly_model_notices < 0:
        raise ValueError("cost and model call counts must not be negative")
    if model_calls == 0:
        value: float | str = "no notices"
    elif weeks_set:
        if not repeats:
            raise ValueError("a weeks-set cost needs at least one repeat")
        value = cost_gbp / len(repeats)
    else:
        value = cost_gbp / model_calls * weekly_model_notices
    return {
        "value": value,
        "count": len(model_notices),
        "labelled": labelled,
        "unlabelled": unlabelled,
        "model_calls": model_calls,
        "errors": _errors(verdicts),
    }
