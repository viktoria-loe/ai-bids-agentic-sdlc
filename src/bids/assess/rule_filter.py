"""The rule filter: keeps a notice for the assessor, or gives it verdict No (glossary)."""

import re
from functools import cache

from bids.assess.config import RuleFilterSettings
from bids.dataset.record import TenderRecord

REASON = "rule filter"


def keeps(record: TenderRecord, settings: RuleFilterSettings) -> bool:
    """True when a CPV code starts with a prefix or the title holds a team word."""
    if any(code.startswith(settings.cpv_prefixes) for code in record.cpv_codes):
        return True
    return _team_words(settings.team_words).search(record.title) is not None


@cache
def _team_words(words: tuple[str, ...]) -> re.Pattern[str]:
    # Whole words in any case: "AI" matches "AI-ready" but not "maintenance".
    if not words:
        return re.compile(r"(?!)")  # no team words: nothing matches
    alternatives = "|".join(re.escape(word) for word in words)
    return re.compile(rf"(?<![^\W_])(?:{alternatives})(?![^\W_])", re.IGNORECASE)
