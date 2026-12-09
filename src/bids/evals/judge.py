"""Judge assessor reasons against the notice and, when available, the label."""

import json
import os
from dataclasses import dataclass
from importlib.resources import files
from typing import Protocol

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from bids.assess.assessor import AssessorOutput
from bids.assess.config import ConfigError
from bids.assess.foundry import ENDPOINT
from bids.assess.prompt import build_prompt
from bids.dataset.record import TenderRecord


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    passed: bool = Field(alias="pass")
    reason: str

    @field_validator("reason")
    @classmethod
    def one_line(cls, value: str) -> str:
        if not value.strip() or "\n" in value or "\r" in value:
            raise ValueError("reason must be one non-blank line")
        return value


class Answers(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    grounded: Question
    matches: Question | None


@dataclass(frozen=True, slots=True)
class Judgement:
    output: dict[str, object] | None
    error: str | None
    tokens_in: int
    tokens_out: int


class Judge(Protocol):
    def judge(self, record: TenderRecord, output: AssessorOutput) -> Judgement: ...


def assessor_reasons(output: AssessorOutput) -> list[str]:
    """Keep the assessor's evolving reason format in one place."""
    return output.reasons


def judgement_from_text(
    text: str, *, has_label_reason: bool, tokens_in: int, tokens_out: int
) -> Judgement:
    try:
        answers = Answers.model_validate_json(text)
        if (answers.matches is not None) != has_label_reason:
            raise ValueError("Matches must be present exactly when a label reason is present")
    except (ValidationError, ValueError):
        return Judgement(None, "judge output did not fit the schema", tokens_in, tokens_out)
    return Judgement(answers.model_dump(by_alias=True), None, tokens_in, tokens_out)


class FoundryJudge:
    def __init__(self, *, client: OpenAI, deployment: str) -> None:
        self._client = client
        self.deployment = deployment

    @classmethod
    def from_environment(cls, deployment: str) -> "FoundryJudge":
        endpoint = os.environ.get(ENDPOINT, "").strip()
        if not endpoint:
            raise ConfigError(f"set {ENDPOINT} to the Foundry project's endpoint")
        project = AIProjectClient(endpoint=endpoint, credential=DefaultAzureCredential())
        return cls(client=project.get_openai_client(), deployment=deployment)

    def judge(self, record: TenderRecord, output: AssessorOutput) -> Judgement:
        _, notice = build_prompt("", record)
        label_reason = record.label_reason.strip() if record.label_reason else ""
        question_schema: dict[str, object] = {
            "type": "object",
            "properties": {"pass": {"type": "boolean"}, "reason": {"type": "string"}},
            "required": ["pass", "reason"],
            "additionalProperties": False,
        }
        schema: dict[str, object] = {
            "type": "object",
            "properties": {
                "grounded": question_schema,
                "matches": question_schema if label_reason else {"type": "null"},
            },
            "required": ["grounded", "matches"],
            "additionalProperties": False,
        }
        prompt = files("bids.evals").joinpath("prompts", "judge.md").read_text(encoding="utf-8")
        completion = self._client.chat.completions.create(
            model=self.deployment,
            messages=[
                {"role": "system", "content": prompt},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "notice": notice,
                            "assessor_reasons": assessor_reasons(output),
                            "label_reason": label_reason or None,
                        }
                    ),
                },
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "judgement", "schema": schema, "strict": True},
            },
        )
        usage = completion.usage
        content = completion.choices[0].message.content if completion.choices else None
        return judgement_from_text(
            content or "",
            has_label_reason=bool(label_reason),
            tokens_in=usage.prompt_tokens if usage else 0,
            tokens_out=usage.completion_tokens if usage else 0,
        )
