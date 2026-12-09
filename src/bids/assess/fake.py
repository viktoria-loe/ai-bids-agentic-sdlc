"""A fake assessor for tests: fixed answers, no model, no network (record 0004)."""

import json
from collections.abc import Mapping

from bids.assess.assessor import Assessment, assessment_from_text
from bids.dataset.record import TenderRecord

DEFAULT_ANSWER = json.dumps(
    {
        "verdict": "Yes",
        "score": 80,
        "fit": ["Fake: fits the profile."],
        "uncertain": [],
        "against": [],
        "facts": dict.fromkeys(("stack", "capacity", "clearance", "location", "support", "mobile")),
    }
)


class FakeAssessor:
    """Answers each notice with the text given for its id, or a Yes.

    The text goes through the same schema check as a real model's output, so an
    answer such as "not json" gives an `error` verdict. Each call costs 1,000
    tokens in and 200 out.
    """

    def __init__(
        self,
        answers: Mapping[str, str] | None = None,
        *,
        tokens_in: int = 1000,
        tokens_out: int = 200,
    ) -> None:
        self.answers = dict(answers or {})
        self.tokens_in = tokens_in
        self.tokens_out = tokens_out
        self.calls: list[str] = []

    def assess(self, record: TenderRecord) -> Assessment:
        self.calls.append(record.id)
        text = self.answers.get(record.id, DEFAULT_ANSWER)
        return assessment_from_text(text, tokens_in=self.tokens_in, tokens_out=self.tokens_out)
