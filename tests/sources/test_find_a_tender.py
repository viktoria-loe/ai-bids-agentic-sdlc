"""Offline tests for the Find a Tender API client."""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest

from bids.sources.find_a_tender import CallReport, FetchError, FindATenderClient, notice_id
from bids.sources.http import Response

BASE = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages"


class Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.waits: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds


class FakeHttp:
    def __init__(self, answers: list[Response | Exception]) -> None:
        self.answers = answers
        self.urls: list[str] = []

    def get(self, url: str) -> Response:
        self.urls.append(url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def response(status: int, data: object = None, headers: dict[str, str] | None = None) -> Response:
    return Response(status, headers or {}, json.dumps(data).encode())


def test_week_follows_pages_and_covers_each_six_hour_window() -> None:
    clock = Clock()
    next_url = BASE + "?cursor=next"
    http = FakeHttp(
        [
            response(200, {"releases": [{"id": "first"}], "links": {"next": next_url}}),
            response(200, {"releases": [{"id": "second"}], "links": {}}),
            *[response(200, {"releases": [], "links": {}}) for _ in range(27)],
        ]
    )
    events: list[CallReport] = []
    client = FindATenderClient(http, clock=clock.time, sleep=clock.sleep, report=events.append)
    start = datetime(2026, 11, 30, tzinfo=UTC)
    releases = client.fetch_week(start, start + timedelta(days=7))

    assert releases == [{"id": "first"}, {"id": "second"}]
    assert http.urls[1] == next_url
    windows = [http.urls[0], *http.urls[2:]]
    assert len(windows) == 28
    for index, url in enumerate(windows):
        params = parse_qs(urlsplit(url).query)
        begin = start + timedelta(hours=6 * index)
        assert params["updatedFrom"] == [begin.strftime("%Y-%m-%dT%H:%M:%S")]
        assert params["updatedTo"] == [
            (begin + timedelta(hours=6) - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%S")
        ]
        assert params["limit"] == ["100"]
    assert clock.waits == [10] * 28
    assert len(events) == 29


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("123456-2026", "123456-2026"),
        ("https://www.find-tender.service.gov.uk/Notice/123456-2026", "123456-2026"),
        ("ocds-h6vhtk-abcdef123", "ocds-h6vhtk-abcdef123"),
    ],
)
def test_notice_link_or_id(value: str, expected: str) -> None:
    assert notice_id(value) == expected


@pytest.mark.parametrize(
    "value",
    ["bad", "https://evil.example/Notice/123456-2026", "123456-2026\n", "../123456-2026"],
)
def test_refuses_anything_other_than_a_notice_link_or_id(value: str) -> None:
    with pytest.raises(ValueError, match="expected.*notice") as error:
        notice_id(value)
    assert "\n" not in str(error.value)


@pytest.mark.parametrize(("headers", "wait"), [({"Retry-After": "17"}, 17), ({}, 60)])
def test_rate_limit_wait_does_not_consume_a_retry(headers: dict[str, str], wait: int) -> None:
    clock = Clock()
    http = FakeHttp([response(429, headers=headers), response(200, {"releases": []})])
    events: list[CallReport] = []
    client = FindATenderClient(
        http, clock=clock.time, sleep=clock.sleep, report=events.append, retries=0
    )
    assert client.fetch_notice("123456-2026") == {"releases": []}
    assert http.urls == [BASE + "/123456-2026"] * 2
    assert clock.waits == [wait]
    assert [event.status for event in events] == [429, 200]
    assert [event.wait_seconds for event in events] == [0, wait]


def test_transient_failures_retry_with_growing_waits_then_stop() -> None:
    clock = Clock()
    http = FakeHttp([response(500), TimeoutError(), response(503), response(502)])
    events: list[CallReport] = []
    client = FindATenderClient(http, clock=clock.time, sleep=clock.sleep, report=events.append)
    with pytest.raises(FetchError, match="123456-2026.*502.*") as error:
        client.fetch_notice("123456-2026")
    assert "try again" in str(error.value)
    assert "\n" not in str(error.value)
    assert clock.waits == [10, 20, 40]
    assert [event.status for event in events] == [500, "timeout", 503, 502]


def test_client_error_is_not_retried() -> None:
    clock = Clock()
    http = FakeHttp([response(400)])
    client = FindATenderClient(http, clock=clock.time, sleep=clock.sleep)
    with pytest.raises(FetchError, match="123456-2026.*400"):
        client.fetch_notice("123456-2026")
    assert len(http.urls) == 1
    assert clock.waits == []
