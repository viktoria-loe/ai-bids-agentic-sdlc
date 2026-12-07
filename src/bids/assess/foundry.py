"""The real assessor: a model deployment in the Foundry project (records 0001, 0006).

It signs in with `DefaultAzureCredential` and holds no key. Configuration is
two names, from the environment: `BIDS_FOUNDRY_ENDPOINT` (the project's
endpoint) and `BIDS_MODEL_DEPLOYMENT`. Tests never call it (record 0004).
"""

import os

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from openai import OpenAI
from openai.types.chat import ChatCompletion

from bids.assess.assessor import OUTPUT_SCHEMA, Assessment, assessment_from_text
from bids.assess.config import ConfigError
from bids.assess.prompt import build_prompt
from bids.dataset.record import TenderRecord

ENDPOINT = "BIDS_FOUNDRY_ENDPOINT"
DEPLOYMENT = "BIDS_MODEL_DEPLOYMENT"


def deployment_from_environment() -> str:
    return _setting(DEPLOYMENT)


class FoundryAssessor:
    """Asks the deployment for each notice's verdict, as structured output."""

    def __init__(self, *, client: OpenAI, deployment: str, profile: str) -> None:
        self._client = client
        self.deployment = deployment
        self._profile = profile

    @classmethod
    def from_environment(cls, *, profile: str) -> "FoundryAssessor":
        endpoint = _setting(ENDPOINT)
        deployment = _setting(DEPLOYMENT)
        project = AIProjectClient(endpoint=endpoint, credential=DefaultAzureCredential())
        return cls(client=project.get_openai_client(), deployment=deployment, profile=profile)

    def assess(self, record: TenderRecord) -> Assessment:
        system, user = build_prompt(self._profile, record)
        completion = self._client.chat.completions.create(
            model=self.deployment,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "assessment", "schema": OUTPUT_SCHEMA, "strict": True},
            },
        )
        return assessment_from_completion(completion)


def assessment_from_completion(completion: ChatCompletion) -> Assessment:
    """The schema check on one completion, with its token counts."""
    usage = completion.usage
    tokens_in = usage.prompt_tokens if usage else 0
    tokens_out = usage.completion_tokens if usage else 0
    content = completion.choices[0].message.content if completion.choices else None
    if content is None:
        return Assessment(
            output=None,
            error="model output did not fit the schema: no content",
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )
    return assessment_from_text(content, tokens_in=tokens_in, tokens_out=tokens_out)


def _setting(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        what = (
            "the Foundry project's endpoint" if name == ENDPOINT else "the model deployment's name"
        )
        raise ConfigError(f"set {name} to {what}")
    return value
