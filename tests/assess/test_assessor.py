"""Checking the model's output against the verdict schema (records 0005, 0009; #30)."""

import json

import pytest
from openai.types.chat import ChatCompletion

from bids.assess.assessor import OUTPUT_SCHEMA, AssessorOutput, assessment_from_text
from bids.assess.config import ConfigError
from bids.assess.fake import FakeAssessor
from bids.assess.foundry import FoundryAssessor, assessment_from_completion
from bids.dataset.record import TenderRecord

FACTS = dict.fromkeys(("stack", "capacity", "clearance", "location", "support", "mobile"))
GOOD = {
    "verdict": "Maybe",
    "score": 55,
    "fit": ["Licences, with some integration work."],
    "uncertain": [],
    "against": [],
    "facts": FACTS,
}


def test_output_that_fits_the_schema_is_an_assessment() -> None:
    assessment = assessment_from_text(json.dumps(GOOD), tokens_in=900, tokens_out=60)

    assert assessment.output is not None
    assert assessment.output.model_dump() == GOOD
    assert assessment.error is None
    assert (assessment.tokens_in, assessment.tokens_out) == (900, 60)


def test_model_response_schema_requires_all_output_and_fact_fields() -> None:
    schema = json.loads(json.dumps(OUTPUT_SCHEMA))
    assert schema["required"] == list(AssessorOutput.model_fields)
    assert set(schema["properties"]) == set(GOOD)
    assert schema["additionalProperties"] is False
    facts = schema["properties"]["facts"]
    assert set(facts["required"]) == set(FACTS)
    assert set(facts["properties"]) == set(FACTS)
    assert facts["additionalProperties"] is False
    assert all(value == {"type": ["string", "null"]} for value in facts["properties"].values())


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("Sure! This looks like a Yes.", "not JSON"),
        (json.dumps({**GOOD, "verdict": "Fit but not bid"}), "verdict"),
        (json.dumps({**GOOD, "score": 101}), "score"),
        (json.dumps({**GOOD, "score": "high"}), "score"),
        (json.dumps({**GOOD, "fit": []}), "at least one point"),
        (json.dumps({"verdict": "Yes", "score": 80}), "fit"),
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


@pytest.mark.parametrize("field", ["fit", "uncertain", "against"])
@pytest.mark.parametrize("size", [0, 1, 4])
def test_each_point_list_passes_zero_to_four_points_through(field: str, size: int) -> None:
    points = [f"Point {number}." for number in range(size)]
    answer = {**GOOD, "uncertain": ["Tech stack not stated."], field: points}
    result = assessment_from_text(json.dumps(answer), tokens_in=1, tokens_out=1)

    assert result.error is None
    assert result.output is not None
    assert getattr(result.output, field) == points


@pytest.mark.parametrize("field", ["fit", "uncertain", "against"])
@pytest.mark.parametrize("size", [5, 9])
def test_a_point_list_over_four_keeps_its_first_four(field: str, size: int) -> None:
    points = [f"Point {number}." for number in range(size)]
    result = assessment_from_text(json.dumps({**GOOD, field: points}), tokens_in=1, tokens_out=1)

    assert result.error is None
    assert result.output is not None
    assert getattr(result.output, field) == points[:4]
    assert result.output.verdict == GOOD["verdict"]
    assert result.output.score == GOOD["score"]


@pytest.mark.parametrize("field", ["fit", "uncertain", "against"])
def test_a_point_list_that_is_not_a_list_is_still_an_error(field: str) -> None:
    result = assessment_from_text(
        json.dumps({**GOOD, field: "One point."}), tokens_in=1, tokens_out=1
    )

    assert result.output is None
    assert result.error is not None and field in result.error


@pytest.mark.parametrize("field", list(GOOD))
def test_every_output_field_is_required(field: str) -> None:
    answer = {key: value for key, value in GOOD.items() if key != field}
    result = assessment_from_text(json.dumps(answer), tokens_in=1, tokens_out=1)

    assert result.output is None
    assert result.error is not None and field in result.error


@pytest.mark.parametrize("field", list(FACTS))
@pytest.mark.parametrize("value", [None, "Not stated", 3])
def test_facts_are_required_nullable_strings(field: str, value: object) -> None:
    result = assessment_from_text(
        json.dumps({**GOOD, "facts": {**FACTS, field: value}}), tokens_in=1, tokens_out=1
    )
    assert (result.output is not None) == (value is None or isinstance(value, str))
    missing = {key: value for key, value in FACTS.items() if key != field}
    result = assessment_from_text(json.dumps({**GOOD, "facts": missing}), tokens_in=1, tokens_out=1)
    assert result.output is None
    assert result.error is not None and f"facts.{field}" in result.error


def test_the_fake_answers_by_notice_id_and_records_its_calls() -> None:
    fake = FakeAssessor(answers={"n-2": "not json"})

    first = fake.assess(TenderRecord(id="n-1", source="fixture", title="One"))
    second = fake.assess(TenderRecord(id="n-2", source="fixture", title="Two"))

    assert first.output is not None and first.output.verdict == "Yes"
    assert first.output.facts.model_dump() == FACTS
    assert first.output.uncertain == []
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
