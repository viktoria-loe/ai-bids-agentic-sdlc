"""The assessor asks for notice-grounded points and nullable delivery facts."""

from bids.assess.prompt import build_prompt
from bids.dataset.record import TenderRecord


def test_prompt_requests_categories_facts_and_missing_information_for_maybe() -> None:
    system, user = build_prompt(
        "Synthetic profile.", TenderRecord(id="a", source="fixture", title="Synthetic notice")
    )
    for field in ("fit", "uncertain", "against", "facts"):
        assert field in system
    for field in ("stack", "capacity", "clearance", "location", "support", "mobile"):
        assert field in system
    for term in ("team size", "tech stack", "scope", "duration", "security clearance", "value"):
        assert term in system
    assert "null" in system
    assert "Maybe" in system
    assert "Synthetic profile." in system
    assert "Synthetic notice" in user
