"""The judge validates structured answers without calling a model."""

import json

import pytest

from bids.evals.judge import judgement_from_text


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("not JSON", False),
        (
            json.dumps({"grounded": {"pass": True, "reason": "first\nsecond"}, "matches": None}),
            False,
        ),
        (json.dumps({"grounded": {"pass": "yes", "reason": "reason"}, "matches": None}), False),
        (json.dumps({"grounded": {"pass": True, "reason": "reason"}, "matches": None}), True),
        (
            json.dumps(
                {
                    "grounded": {"pass": True, "reason": "reason"},
                    "matches": {"pass": True, "reason": "reason"},
                }
            ),
            False,
        ),
    ],
)
def test_malformed_answers_are_errors_with_token_usage(text: str, label: bool) -> None:
    result = judgement_from_text(text, has_label_reason=label, tokens_in=12, tokens_out=7)
    assert result.output is None
    assert result.error
    assert (result.tokens_in, result.tokens_out) == (12, 7)
