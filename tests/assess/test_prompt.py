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


def _system() -> str:
    record = TenderRecord(id="a", source="fixture", title="Synthetic notice")
    return " ".join(build_prompt("Synthetic profile.", record)[0].split())


def test_prompt_judges_the_work_asked_for_not_the_subject() -> None:
    system = _system()
    assert "the work the buyer asks a supplier to deliver" in system
    assert "not the subject of the notice" in system


def test_prompt_holds_a_no_rule_and_forbids_assumed_details() -> None:
    system = _system()
    assert "is a No and the notice is plainly of that kind, answer No" in system
    assert "do not assume a detail the notice does not state" in system
    assert "the specific rule decides" in system


def test_prompt_counts_a_missing_detail_only_when_the_profile_says_it_matters() -> None:
    assert "only when the profile says that detail matters" in _system()


def test_prompt_caps_each_list_at_four_points() -> None:
    assert "zero to four short points, never more than four" in _system()
