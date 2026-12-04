"""The synthetic fixture every test and `bids assess` run on (records 0003 and 0004)."""

from pathlib import Path

from bids.dataset.load import load_records
from bids.dataset.record import LABELS

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "notices.jsonl"


def test_the_fixture_loads_with_at_least_five_notices() -> None:
    assert len(load_records(FIXTURE)) >= 5


def test_the_fixture_holds_every_label() -> None:
    labels = {record.label for record in load_records(FIXTURE)}

    assert set(LABELS) <= labels


def test_the_fixture_holds_a_wrong_ask_and_an_unlabelled_notice() -> None:
    records = load_records(FIXTURE)

    assert any(record.label_group == "wrong-ask" for record in records)
    assert any(record.label is None for record in records)


def test_the_fixture_links_only_to_example_org() -> None:
    urls = [record.url for record in load_records(FIXTURE)]

    assert all(url is not None and url.startswith("https://example.org/") for url in urls)
