"""The `Assessor` interface and the verdict schema its model must fill (records 0004, 0009).

Tests use `bids.assess.fake.FakeAssessor`; real runs use
`bids.assess.foundry.FoundryAssessor`.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from bids.dataset.record import TenderRecord

Verdict = Literal["Yes", "Maybe", "No"]

# The schema the model is asked to fill, kept to what every deployment's
# structured output accepts. The model below checks the ranges.
OUTPUT_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["Yes", "Maybe", "No"]},
        "score": {"type": "integer"},
        "reasons": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["verdict", "score", "reasons"],
    "additionalProperties": False,
}


class AssessorOutput(BaseModel):
    """One notice's verdict, as the model gives it."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    verdict: Verdict
    score: int = Field(ge=0, le=100)
    reasons: list[str] = Field(min_length=1, max_length=5)


@dataclass(frozen=True, slots=True)
class Assessment:
    """The assessor's answer for one notice: an output, or the error that replaced it."""

    output: AssessorOutput | None
    error: str | None
    tokens_in: int
    tokens_out: int


class Assessor(Protocol):
    """The model step. It judges one notice that passed the rule filter."""

    def assess(self, record: TenderRecord) -> Assessment: ...


def assessment_from_text(text: str, *, tokens_in: int, tokens_out: int) -> Assessment:
    """Check the model's text against the schema; output that does not fit is an error."""
    try:
        output = AssessorOutput.model_validate_json(text)
    except ValidationError as error:
        return Assessment(
            output=None,
            error=f"model output did not fit the schema: {_describe(error)}",
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )
    return Assessment(output=output, error=None, tokens_in=tokens_in, tokens_out=tokens_out)


def _describe(error: ValidationError) -> str:
    problems: list[str] = []
    for problem in error.errors():
        if problem["type"] == "json_invalid":
            problems.append("not JSON")
            continue
        where = ".".join(str(part) for part in problem["loc"])
        problems.append(f"{where}: {problem['msg']}" if where else problem["msg"])
    return "; ".join(problems)
