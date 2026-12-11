"""The judge validates structured answers without calling a model."""

import json
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock

import pytest
from openai import OpenAI

from bids.assess.assessor import AssessorOutput
from bids.assess.fake import DEFAULT_ANSWER
from bids.dataset.record import TenderRecord
from bids.evals.judge import FoundryJudge, assessor_reasons, judgement_from_text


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


@pytest.mark.parametrize("reason", [None, "Synthetic label reason"])
def test_foundry_judge_sends_only_applicable_questions(reason: str | None) -> None:
    answer = {
        "grounded": {"pass": True, "reason": "Supported."},
        "matches": {"pass": False, "reason": "Different."} if reason else None,
    }
    client = Mock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(answer)))],
        usage=SimpleNamespace(prompt_tokens=42, completion_tokens=8),
    )
    judge = FoundryJudge(client=cast(OpenAI, client), deployment="synthetic-judge")
    record = TenderRecord(
        id="synthetic",
        source="fixture",
        title="AI",
        description="Synthetic text.",
        label_reason=reason,
    )
    output = AssessorOutput.model_validate_json(
        json.dumps(
            {
                **json.loads(DEFAULT_ANSWER),
                "fit": ["Synthetic text."],
                "uncertain": ["Team size not stated."],
                "against": ["On-site support."],
            }
        )
    )
    result = judge.judge(record, output)

    assert result.output == answer
    assert (result.tokens_in, result.tokens_out) == (42, 8)
    request = client.chat.completions.create.call_args.kwargs
    assert request["model"] == "synthetic-judge"
    assert "Grounded" in request["messages"][0]["content"]
    user = json.loads(request["messages"][1]["content"])
    assert user["label_reason"] == reason
    assert user["assessor_reasons"] == [
        "Fit: Synthetic text.",
        "Uncertain: Team size not stated.",
        "Against: On-site support.",
    ]
    matches_schema = request["response_format"]["json_schema"]["schema"]["properties"]["matches"]
    assert matches_schema["type"] == ("object" if reason else "null")


def test_assessor_reasons_omits_empty_categories() -> None:
    output = AssessorOutput.model_validate_json(DEFAULT_ANSWER)
    assert assessor_reasons(output) == ["Fit: Fake: fits the profile."]
