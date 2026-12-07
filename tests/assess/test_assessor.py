"""Checking the model's output against the verdict schema (records 0005, 0009; #30)."""

import json

import pytest
from openai.types.chat import ChatCompletion

from bids.assess.assessor import AssessorOutput, assessment_from_text
from bids.assess.config import ConfigError
from bids.assess.fake import FakeAssessor
from bids.assess.foundry import FoundryAssessor, assessment_from_completion
from bids.dataset.record import TenderRecord

GOOD = {"verdict": "Maybe", "score": 55, "reasons": ["Licences, with some integration work."]}


def test_output_that_fits_the_schema_is_an_assessment() -> None:
    assessment = assessment_from_text(json.dumps(GOOD), tokens_in=900, tokens_out=60)

    assert assessment.output == AssessorOutput(
        verdict="Maybe", score=55, reasons=["Licences, with some integration work."]
    )
    assert assessment.error is None
    assert (assessment.tokens_in, assessment.tokens_out) == (900, 60)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("Sure! This looks like a Yes.", "not JSON"),
        (json.dumps({**GOOD, "verdict": "Fit but not bid"}), "verdict"),
        (json.dumps({**GOOD, "score": 101}), "score"),
        (json.dumps({**GOOD, "score": "high"}), "score"),
        (json.dumps({**GOOD, "reasons": []}), "reasons"),
        (json.dumps({"verdict": "Yes", "score": 80}), "reasons"),
        (json.dumps({**GOOD, "confidence": 0.9}), "confidence"),
    ],
)
def test_output_that_does_not_fit_is_an_error_with_the_reason(text: str, problem: str) -> None:
    assessment = assessment_from_text(text, tokens_in=900, tokens_out=60)

    assert assessment.output is None
    assert assessment.error is not None
    assert assessment.error.startswith("model output did not fit the schema")
    assert problem in assessment.error
    assert (assessment.tokens_in, assessment.tokens_out) == (900, 60)


def test_the_fake_answers_by_notice_id_and_records_its_calls() -> None:
    fake = FakeAssessor(answers={"n-2": "not json"})

    first = fake.assess(TenderRecord(id="n-1", source="fixture", title="One"))
    second = fake.assess(TenderRecord(id="n-2", source="fixture", title="Two"))

    assert first.output is not None and first.output.verdict == "Yes"
    assert second.error is not None
    assert fake.calls == ["n-1", "n-2"]


def completion(content: str | None) -> ChatCompletion:
    return ChatCompletion.model_validate(
        {
            "id": "c-1",
            "object": "chat.completion",
            "created": 0,
            "model": "test-deployment",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": content},
                }
            ],
            "usage": {"prompt_tokens": 1200, "completion_tokens": 80, "total_tokens": 1280},
        }
    )


def test_a_foundry_completion_becomes_an_assessment_with_its_tokens() -> None:
    assessment = assessment_from_completion(completion(json.dumps(GOOD)))

    assert assessment.output is not None and assessment.output.score == 55
    assert (assessment.tokens_in, assessment.tokens_out) == (1200, 80)


def test_a_foundry_completion_with_no_content_is_an_error() -> None:
    assessment = assessment_from_completion(completion(None))

    assert assessment.error is not None
    assert assessment.tokens_in == 1200


def test_the_foundry_assessor_needs_its_two_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BIDS_FOUNDRY_ENDPOINT", raising=False)
    monkeypatch.setenv("BIDS_MODEL_DEPLOYMENT", "test-deployment")

    with pytest.raises(ConfigError, match="BIDS_FOUNDRY_ENDPOINT"):
        FoundryAssessor.from_environment(profile="A team.")
