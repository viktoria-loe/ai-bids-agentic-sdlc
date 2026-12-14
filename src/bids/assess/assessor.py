"""The `Assessor` interface and the verdict schema its model must fill (records 0004, 0009).

Tests use `bids.assess.fake.FakeAssessor`; real runs use
`bids.assess.foundry.FoundryAssessor`.
"""

from dataclasses import dataclass
from typing import Literal, Protocol, Self, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from bids.dataset.record import TenderRecord

Verdict = Literal["Yes", "Maybe", "No"]

# The most points a reader sees in each of fit, uncertain and against.
MAX_POINTS = 4

# The schema the model is asked to fill, kept to what every deployment's
# structured output accepts. The model below checks the ranges.
OUTPUT_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["Yes", "Maybe", "No"]},
        "score": {"type": "integer"},
        "fit": {"type": "array", "items": {"type": "string"}},
        "uncertain": {"type": "array", "items": {"type": "string"}},
        "against": {"type": "array", "items": {"type": "string"}},
        "facts": {
            "type": "object",
            "properties": {
                name: {"type": ["string", "null"]}
                for name in ("stack", "capacity", "clearance", "location", "support", "mobile")
            },
            "required": ["stack", "capacity", "clearance", "location", "support", "mobile"],
            "additionalProperties": False,
        },
    },
    "required": ["verdict", "score", "fit", "uncertain", "against", "facts"],
    "additionalProperties": False,
}


class AssessorFacts(BaseModel):
    """Delivery facts stated in the notice, or null when it does not say."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    stack: str | None
    capacity: str | None
    clearance: str | None
    location: str | None
    support: str | None
    mobile: str | None


class AssessorOutput(BaseModel):
    """One notice's verdict, as the model gives it."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    verdict: Verdict
    score: int = Field(ge=0, le=100)
    fit: list[str] = Field(max_length=MAX_POINTS)
    uncertain: list[str] = Field(max_length=MAX_POINTS)
    against: list[str] = Field(max_length=MAX_POINTS)
    facts: AssessorFacts

    @field_validator("fit", "uncertain", "against", mode="before")
    @classmethod
    def keep_the_first_points(cls, points: object) -> object:
        """Cut a list over the cap to its first points: a spare point must not lose a notice."""
        if isinstance(points, list):
            return cast(list[object], points)[:MAX_POINTS]
        return points

    @model_validator(mode="after")
    def has_a_point(self) -> Self:
        if not (self.fit or self.uncertain or self.against):
            raise ValueError("at least one point is required across fit, uncertain and against")
        return self

    @property
    def points(self) -> list[str]:
        """Flatten the categories for readers that need one list."""
        return [
            f"{category}: {point}"
            for category, points in (
                ("Fit", self.fit),
                ("Uncertain", self.uncertain),
                ("Against", self.against),
            )
            for point in points
        ]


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
