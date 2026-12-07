"""Known answers for the five measures in record 0009."""

import json
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import cast

import pytest

from bids.evals import measures

NOTICES: measures.Rows = [
    {"id": "a", "label": "Yes"},
    {"id": "b", "label": "Fit but not bid"},
    {"id": "c", "label": "No", "label_group": "wrong-ask"},
    {"id": "d", "label": "Maybe"},
    {"id": "e", "label": None},
]
REPEATS: measures.Repeats = [
    [
        {"id": "a", "verdict": "Yes"},
        {"id": "b", "verdict": "Maybe"},
        {"id": "c", "verdict": "Yes"},
        {"id": "d", "verdict": "Maybe"},
        {"id": "e", "verdict": "No"},
    ],
    [
        {"id": "a", "verdict": "Yes"},
        {"id": "b", "verdict": "Yes"},
        {"id": "c", "verdict": "No"},
        {"id": "d", "verdict": "error"},
        {"id": "e", "verdict": "No"},
    ],
    [
        {"id": "a", "verdict": "No"},
        {"id": "b", "verdict": "Yes"},
        {"id": "c", "verdict": "Maybe"},
        {"id": "d", "verdict": "Maybe"},
        {"id": "e", "verdict": "No"},
    ],
]
MODEL_CALL_IDS = [["a", "b"], ["a", "b"], ["a", "b"]]


def test_recall_on_yes_and_surfaced_average_over_repeats() -> None:
    result = measures.recall_on_yes(notices=NOTICES, repeats=REPEATS)
    assert result == {
        "value": pytest.approx((1 / 2 + 2 / 2 + 1 / 2) / 3),
        "surfaced": pytest.approx((2 / 2 + 2 / 2 + 1 / 2) / 3),
        "count": 2,
        "labelled": 2,
        "unlabelled": 1,
        "errors": 1,
    }


def test_wrong_asks_and_surfaced_average_over_repeats() -> None:
    result = measures.yes_to_wrong_asks(notices=NOTICES, repeats=REPEATS)
    assert result["value"] == pytest.approx(1 / 3)
    assert result["surfaced"] == pytest.approx(2 / 3)
    assert (result["count"], result["labelled"], result["unlabelled"]) == (1, 1, 1)


def test_agreement_maps_fit_but_not_bid_and_errors_never_agree() -> None:
    result = measures.agreement(notices=NOTICES, repeats=REPEATS)
    assert result["value"] == pytest.approx((2 / 4 + 3 / 4 + 2 / 4) / 3)
    assert (result["count"], result["labelled"], result["unlabelled"]) == (4, 4, 1)


def test_stability_includes_unlabelled_and_errors_are_unstable() -> None:
    result = measures.stability(notices=NOTICES, repeats=REPEATS)
    assert result == {"value": 1 / 5, "count": 5, "labelled": 4, "unlabelled": 1, "errors": 1}
    errors: measures.Repeats = [[{"id": "d", "verdict": "error"}]] * 3
    assert measures.stability(notices=[NOTICES[3]], repeats=errors)["value"] == 0


def test_stability_needs_at_least_three_repeats() -> None:
    assert measures.stability(notices=NOTICES, repeats=REPEATS[:2])["value"] == "not measured"


def test_weekly_cost_uses_model_calls_and_not_all_notices() -> None:
    result = measures.cost_per_week(
        notices=NOTICES,
        repeats=REPEATS,
        cost_gbp=0.12,
        model_call_ids=MODEL_CALL_IDS,
        weekly_model_notices=100,
    )
    assert result == {
        "value": pytest.approx(2.0),
        "count": 2,
        "labelled": 2,
        "unlabelled": 1,
        "model_calls": 6,
        "errors": 1,
    }
    assert measures.cost_per_week(
        notices=NOTICES, repeats=REPEATS, cost_gbp=0.12, model_call_ids=MODEL_CALL_IDS
    )["value"] == pytest.approx(2.12)
    assert measures.cost_per_week(
        notices=NOTICES,
        repeats=REPEATS,
        cost_gbp=0.12,
        model_call_ids=MODEL_CALL_IDS,
        weeks_set=True,
    )["value"] == pytest.approx(0.04)


def test_empty_bases_and_unlabelled_wrong_asks() -> None:
    notices: measures.Rows = [{"id": "e", "label": None, "label_group": "wrong-ask"}]
    repeats: measures.Repeats = [[{"id": "e", "verdict": "Yes"}]]
    for evaluator in (measures.recall_on_yes, measures.yes_to_wrong_asks, measures.agreement):
        result = evaluator(notices=notices, repeats=repeats)
        assert result["value"] == "no labelled notices"
        assert (result["count"], result["labelled"], result["unlabelled"]) == (0, 0, 1)
    assert (
        measures.cost_per_week(notices=notices, repeats=repeats, cost_gbp=0, model_call_ids=[[]])[
            "value"
        ]
        == "no notices"
    )


@pytest.mark.parametrize("repeat_index", [0, 1, 2])
@pytest.mark.parametrize("every_repeat", [False, True])
def test_missing_verdicts_reject_every_measure(repeat_index: int, every_repeat: bool) -> None:
    notices: measures.Rows = [
        {"id": "easy", "label": "Yes"},
        {"id": "hard", "label": "Yes"},
        {"id": "no1", "label": "No"},
    ]
    full: measures.Rows = [
        {"id": "easy", "verdict": "Yes"},
        {"id": "hard", "verdict": "No"},
        {"id": "no1", "verdict": "No"},
    ]
    assert measures.recall_on_yes(notices=notices, repeats=[full] * 3)["value"] == 0.5
    repeats = [full.copy() for _ in range(3)]
    if every_repeat:
        repeats = [full[:1] for _ in range(3)]
    else:
        repeats[repeat_index] = full[:1]
    for evaluator in (
        measures.recall_on_yes,
        measures.yes_to_wrong_asks,
        measures.agreement,
        measures.stability,
    ):
        with pytest.raises(ValueError) as exc:
            evaluator(notices=notices, repeats=repeats)
        assert f"repeat {1 if every_repeat else repeat_index + 1}" in str(exc.value)
        assert "hard" in str(exc.value) and "no1" in str(exc.value)
    with pytest.raises(ValueError) as exc:
        measures.cost_per_week(
            notices=notices, repeats=repeats, cost_gbp=0, model_call_ids=[[], [], []]
        )
    assert f"repeat {1 if every_repeat else repeat_index + 1}" in str(exc.value)
    assert "hard" in str(exc.value) and "no1" in str(exc.value)


def test_empty_stability_and_cost_bases_are_no_notices() -> None:
    assert measures.stability(notices=[], repeats=[[], [], []])["value"] == "no notices"
    assert (
        measures.cost_per_week(notices=[], repeats=[[]], cost_gbp=0, model_call_ids=[[]])["value"]
        == "no notices"
    )


def test_missing_unlabelled_notice_is_rejected() -> None:
    repeats = [repeat[:-1] for repeat in REPEATS]
    with pytest.raises(ValueError, match="repeat 1.*e"):
        measures.agreement(notices=NOTICES, repeats=repeats)


def test_every_measure_counts_all_error_verdicts() -> None:
    notices: measures.Rows = [{"id": "a", "label": "Yes"}, {"id": "b", "label": None}]
    repeats: measures.Repeats = [
        [{"id": "a", "verdict": "error"}, {"id": "b", "verdict": "error"}],
        [{"id": "a", "verdict": "Yes"}, {"id": "b", "verdict": "error"}],
        [{"id": "a", "verdict": "No"}, {"id": "b", "verdict": "No"}],
    ]
    for evaluator in (
        measures.recall_on_yes,
        measures.yes_to_wrong_asks,
        measures.agreement,
        measures.stability,
    ):
        assert evaluator(notices=notices, repeats=repeats)["errors"] == 3
    assert (
        measures.cost_per_week(
            notices=notices, repeats=repeats, cost_gbp=0, model_call_ids=[[], [], []]
        )["errors"]
        == 3
    )


def test_evaluators_work_with_azure_evaluate(tmp_path: Path) -> None:
    evaluate = cast(Callable[..., dict[str, object]], import_module("azure.ai.evaluation").evaluate)
    data = tmp_path / "run.jsonl"
    data.write_text(
        json.dumps(
            {
                "notices": NOTICES,
                "repeats": REPEATS,
                "cost_gbp": 0.12,
                "model_call_ids": MODEL_CALL_IDS,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    result = evaluate(
        data=data,
        evaluators={
            "recall": measures.recall_on_yes,
            "wrong": measures.yes_to_wrong_asks,
            "agreement": measures.agreement,
            "stability": measures.stability,
            "cost": measures.cost_per_week,
        },
        fail_on_evaluator_errors=True,
    )
    row = cast(list[dict[str, object]], result["rows"])[0]
    assert row["outputs.recall.value"] == pytest.approx(2 / 3)
    assert row["outputs.wrong.value"] == pytest.approx(1 / 3)
    assert row["outputs.agreement.value"] == pytest.approx(7 / 12)
    assert row["outputs.stability.value"] == pytest.approx(1 / 5)
    assert row["outputs.cost.value"] == pytest.approx(2.12)
    for name in ("recall", "wrong", "agreement", "stability", "cost"):
        assert row[f"outputs.{name}.errors"] == 1
