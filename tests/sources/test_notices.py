"""Synthetic Find a Tender releases mapped without a network call."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from bids.sources.notices import map_release, records_for_week

MONDAY = date(2026, 6, 1)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "find_a_tender"


def release(
    notice_id: str,
    ocid: str,
    published: str,
    notice_type: str | None = "UK4",
    title: str = "Synthetic service",
    buyer: str = "Example authority",
) -> dict[str, Any]:
    document: dict[str, Any] = {"id": notice_id, "datePublished": published}
    if notice_type is not None:
        document["noticeType"] = notice_type
    return {
        "id": notice_id,
        "ocid": ocid,
        "date": published,
        "tag": ["tender"],
        "buyer": {"name": buyer},
        "tender": {"title": title, "documents": [document]},
    }


def move_documents(item: dict[str, Any], location: str) -> None:
    documents = item["tender"].pop("documents")
    documents.insert(0, {"id": "different", "noticeType": "UK7"})
    if location in ("awards", "contracts"):
        item[location] = [{}, {"documents": documents}]
    else:
        item.setdefault(location, {})["documents"] = documents


@pytest.mark.parametrize("location", ["tender", "planning", "awards", "contracts"])
def test_matching_document_supplies_type_and_publication_date(location: str) -> None:
    item = release("000001-2026", "a", "2026-06-01T10:00:00Z")
    move_documents(item, location)
    item["date"] = "2026-06-08T10:00:00Z"
    assert map_release(item).notice_type == "UK4"
    result = records_for_week([item], MONDAY)
    assert result.counts.kept_by_type == {"UK4": 1}
    assert result.counts.outside_week == 0
    item["date"] = "2026-06-01T10:00:00Z"
    container = item[location][-1] if location in ("awards", "contracts") else item[location]
    container["documents"][-1]["datePublished"] = "2026-06-08T10:00:00Z"
    assert records_for_week([item], MONDAY).counts.outside_week == 1
    del container["documents"][-1]["datePublished"]
    assert records_for_week([item], MONDAY).counts.kept_by_type == {"UK4": 1}


@pytest.mark.parametrize("notice_type", ["UK1", "UK2", "UK3"])
def test_planning_opportunities_are_kept_without_optional_fields(notice_type: str) -> None:
    item = release("000001-2026", "a", "2026-06-01T10:00:00Z", notice_type)
    move_documents(item, "planning")
    result = records_for_week([item], MONDAY)
    assert result.counts.kept_by_type == {notice_type: 1}
    assert result.records == [map_release(item)]
    assert result.records[0].value is None
    assert result.records[0].deadline is None


def test_matching_untyped_document_does_not_hide_a_typed_match() -> None:
    item = release("000001-2026", "a", "2026-06-01T10:00:00Z", "UK2")
    move_documents(item, "planning")
    item["tender"]["documents"] = [{"id": item["id"], "datePublished": "2026-06-08T10:00:00Z"}]
    assert map_release(item).notice_type == "UK2"
    assert records_for_week([item], MONDAY).counts.kept_by_type == {"UK2": 1}


def test_synthetic_week_counts_each_document_location_and_reconciles() -> None:
    releases = json.loads((FIXTURES / "document_locations.json").read_text(encoding="utf-8"))
    result = records_for_week(releases, MONDAY)
    counts = result.counts
    assert counts.releases_read == 5
    assert counts.kept_by_type == {"UK2": 1, "UK4": 1}
    assert counts.dropped_by_type == {"UK6": 1, "UK7": 1, "no notice type": 1}
    assert counts.outside_week == 0
    assert counts.merged == 0
    assert counts.records == 2
    assert counts.releases_read == (
        sum(counts.kept_by_type.values())
        + sum(counts.dropped_by_type.values())
        + counts.outside_week
    )
    assert [map_release(item).notice_type for item in releases] == [
        "UK2",
        "UK4",
        "UK6",
        "UK7",
        None,
    ]


def test_types_are_taken_only_from_the_matching_document_and_counted() -> None:
    releases = [
        release("000001-2026", "a", "2026-06-01T10:00:00Z", "UK1"),
        release("000002-2026", "b", "2026-06-01T11:00:00Z", "UK2", "Second"),
        release("000003-2026", "c", "2026-06-01T12:00:00Z", "UK3", "Third"),
        release("000004-2026", "d", "2026-06-01T13:00:00Z", "UK4", "Fourth"),
        release("000005-2026", "e", "2026-06-01T14:00:00Z", "UK6"),
        release("000006-2026", "f", "2026-06-01T15:00:00Z", None),
    ]
    releases[-1]["tender"]["documents"].insert(
        0, {"id": "different", "noticeType": "UK4", "datePublished": "2026-06-01T15:00:00Z"}
    )
    result = records_for_week(releases, MONDAY)
    assert [record.notice_type for record in result.records] == ["UK1", "UK2", "UK3", "UK4"]
    assert result.counts.releases_read == 6
    assert result.counts.kept_by_type == {"UK1": 1, "UK2": 1, "UK3": 1, "UK4": 1}
    assert result.counts.dropped_by_type == {"UK6": 1, "no notice type": 1}
    assert result.counts.merged == 0
    assert result.counts.records == 4


def test_latest_per_ocid_then_exact_normalized_buyer_and_title() -> None:
    releases = [
        release("000001-2026", "old", "2026-06-01T10:00:00Z", "UK3", "Design  work", "BUYER"),
        release("000002-2026", "old", "2026-06-02T10:00:00Z", "UK4", "Design work", "Buyer"),
        release("000003-2026", "new", "2026-06-03T10:00:00Z", "UK4", "design work", "buyer"),
        release("000004-2026", "other", "2026-06-04T10:00:00Z", "UK4", "design works", "buyer"),
    ]
    for batch in (releases, list(reversed(releases))):
        result = records_for_week(batch, MONDAY)
        assert [record.id for record in result.records] == ["new", "other"]
        assert result.counts.merged == 2
        assert result.counts.records == 2


def test_missing_buyer_does_not_merge_unrelated_procurements() -> None:
    first = release("000001-2026", "a", "2026-06-01T10:00:00Z")
    second = release("000002-2026", "b", "2026-06-02T10:00:00Z")
    del first["buyer"]
    del second["buyer"]
    assert len(records_for_week([first, second], MONDAY).records) == 2


def test_week_is_local_time_and_uses_matching_document_date_with_release_fallback() -> None:
    before = release("000001-2026", "before", "2026-05-31T22:59:59Z", title="Before")
    start = release("000002-2026", "start", "2026-05-31T23:00:00Z", title="Start")
    sunday = release("000003-2026", "sunday", "2026-06-07T22:59:59Z", title="Sunday")
    monday = release("000004-2026", "monday", "2026-06-07T23:00:00Z", title="Monday")
    sunday["date"] = "2026-06-08T10:00:00Z"
    del start["tender"]["documents"][0]["datePublished"]
    result = records_for_week([monday, sunday, before, start], MONDAY)
    assert [record.id for record in result.records] == ["start", "sunday"]
    assert result.counts.releases_read == 4
    assert result.counts.kept_by_type == {"UK4": 2}


@pytest.mark.parametrize("location", ["tender", "planning"])
def test_maps_fields_and_lots_independently_of_week(location: str) -> None:
    item = release("123456-2026", "ocds-example", "2026-06-02T10:00:00Z", "UK3")
    move_documents(item, location)
    item["tender"].update(
        {
            "description": "Overall description",
            "classification": {"scheme": "CPV", "id": "12345678"},
            "items": [
                {
                    "additionalClassifications": [
                        {"scheme": "CPV", "id": "87654321"},
                        {"scheme": "OTHER", "id": "ignored"},
                    ]
                },
                {"additionalClassifications": [{"scheme": "CPV", "id": "11111111"}]},
            ],
            "value": {"amount": 123.5, "currency": "GBP"},
            "tenderPeriod": {"endDate": "2026-07-01T12:00:00Z"},
            "lots": [
                {"title": "First", "description": "First description"},
                {"title": "Second", "description": "Second description"},
            ],
        }
    )
    record = map_release(item)
    assert record.id == "ocds-example"
    assert record.source == "find-a-tender"
    assert record.title == "Synthetic service"
    assert record.buyer == "Example authority"
    assert record.notice_type == "UK3"
    assert record.cpv_codes == ("12345678", "87654321", "11111111")
    assert record.value == 123.5
    assert record.deadline == date(2026, 7, 1)
    assert record.url == "https://www.find-tender.service.gov.uk/Notice/123456-2026"
    assert record.description == (
        "Overall description\n\nLot 1: First\nFirst description"
        "\n\nLot 2: Second\nSecond description"
    )
    assert records_for_week([item], MONDAY).records == [record]


def test_non_pound_and_missing_optional_fields_are_empty() -> None:
    item = release("000001-2026", "a", "2026-06-01T10:00:00Z")
    item["tender"]["value"] = {"amount": 500, "currency": "EUR"}
    record = map_release(item)
    assert record.value is None
    assert record.deadline is None
    assert record.description is None
    assert record.cpv_codes == ()


def test_cpv_codes_are_distinct_in_first_occurrence_order() -> None:
    item = release("000001-2026", "a", "2026-06-01T10:00:00Z")
    item["tender"]["classification"] = {"scheme": "CPV", "id": "12345678"}
    item["tender"]["items"] = [
        {
            "additionalClassifications": [
                {"scheme": "CPV", "id": "87654321"},
                {"scheme": "CPV", "id": "12345678"},
            ]
        },
        {
            "additionalClassifications": [
                {"scheme": "CPV", "id": "87654321"},
                {"scheme": "CPV", "id": "11111111"},
            ]
        },
    ]
    assert map_release(item).cpv_codes == ("12345678", "87654321", "11111111")


def test_counts_reconcile_including_outside_week_releases() -> None:
    releases = [
        release("000001-2026", "a", "2026-05-31T22:59:59Z", "UK4"),
        release("000002-2026", "b", "2026-06-01T10:00:00Z", "UK3"),
        release("000003-2026", "c", "2026-06-02T10:00:00Z", "UK6"),
        release("000004-2026", "d", "2026-06-07T23:00:00Z", "UK6"),
    ]
    counts = records_for_week(releases, MONDAY).counts
    assert counts.outside_week == 2
    assert counts.kept_by_type == {"UK3": 1}
    assert counts.dropped_by_type == {"UK6": 1}
    assert counts.releases_read == (
        sum(counts.kept_by_type.values())
        + sum(counts.dropped_by_type.values())
        + counts.outside_week
    )


def test_ties_have_a_fixed_order_and_winner() -> None:
    releases = [
        release("000002-2026", "b", "2026-06-01T10:00:00Z", title="Same"),
        release("000001-2026", "a", "2026-06-01T10:00:00Z", title="Same"),
        release("000003-2026", "c", "2026-06-01T10:00:00Z", title="Different"),
    ]
    for batch in (releases, list(reversed(releases))):
        assert [record.id for record in records_for_week(batch, MONDAY).records] == ["b", "c"]


def test_rejects_non_monday_week() -> None:
    with pytest.raises(ValueError, match="Monday"):
        records_for_week([], date(2026, 6, 2))


def test_winter_week_boundary_and_same_ocid_tie_are_deterministic() -> None:
    monday = date(2026, 1, 5)
    releases = [
        release("000001-2026", "a", "2026-01-05T00:00:00Z", "UK3"),
        release("000002-2026", "a", "2026-01-05T00:00:00Z", "UK4"),
        release("000003-2026", "b", "2026-01-12T00:00:00Z", title="Next week"),
    ]
    for batch in (releases, list(reversed(releases))):
        result = records_for_week(batch, monday)
        assert [record.notice_type for record in result.records] == ["UK4"]
        assert result.counts.merged == 1


def test_standalone_mapping_does_not_filter_non_opportunity_types() -> None:
    item = release("000001-2026", "a", "2026-06-01T10:00:00Z", "UK6")
    assert map_release(item).notice_type == "UK6"
