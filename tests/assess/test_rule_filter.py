"""The rule filter: the code step before the assessor (glossary, #30)."""

import pytest

from bids.assess.config import RuleFilterSettings
from bids.assess.rule_filter import keeps
from bids.dataset.record import TenderRecord

SETTINGS = RuleFilterSettings(
    cpv_prefixes=("72", "48"),
    team_words=("AI", "machine learning", "Copilot"),
)


def notice(title: str = "Library roof replacement", *cpv_codes: str) -> TenderRecord:
    return TenderRecord(id="n-1", source="fixture", title=title, cpv_codes=cpv_codes)


@pytest.mark.parametrize("cpv", ["72000000", "72400000", "48000000"])
def test_keeps_a_notice_with_an_it_cpv_code(cpv: str) -> None:
    assert keeps(notice("Roof works", "45000000", cpv), SETTINGS)


@pytest.mark.parametrize(
    "title",
    [
        "AI document triage",
        "AI-ready laptops for schools",
        "Support for an ai chatbot",
        "Machine learning for planning",
        "Rollout of COPILOT licences",
    ],
)
def test_keeps_a_notice_with_a_team_word_in_its_title(title: str) -> None:
    assert keeps(notice(title, "45000000"), SETTINGS)


@pytest.mark.parametrize(
    "title",
    [
        "Grounds maintenance",
        "Painting and decorating",
        "Machine hire and learning centre refurbishment",
        "Copilots for the ferry service",
    ],
)
def test_drops_a_team_word_inside_another_word(title: str) -> None:
    assert not keeps(notice(title, "45000000"), SETTINGS)


def test_drops_a_notice_with_neither() -> None:
    assert not keeps(notice("Library roof replacement", "45261000", "1472000"), SETTINGS)


def test_drops_a_notice_with_no_cpv_codes_and_no_team_word() -> None:
    assert not keeps(notice("Street lighting"), SETTINGS)
