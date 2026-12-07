"""Find a Tender release-package client."""

import json
import math
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast
from urllib.parse import urlencode, urlsplit

from bids.sources.http import HttpClient, Response

BASE = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages"
_NOTICE = r"[0-9]{6}-[0-9]{4}"
_OCID = r"ocds-h6vhtk-[0-9a-fA-F]+"


class FetchError(Exception):
    """A fetch could not be completed."""


@dataclass(frozen=True, slots=True)
class CallReport:
    target: str
    status: int | str
    wait_seconds: float


def notice_id(value: str) -> str:
    if re.fullmatch(rf"(?:{_NOTICE}|{_OCID})", value):
        return value
    match = re.fullmatch(rf"https://www\.find-tender\.service\.gov\.uk/Notice/({_NOTICE})", value)
    if match:
        return match.group(1)
    raise ValueError("expected a Find a Tender notice link or notice id")


class FindATenderClient:
    def __init__(
        self,
        http: HttpClient,
        *,
        pace_seconds: float = 10,
        window_hours: int = 6,
        retries: int = 3,
        retry_wait_seconds: float = 10,
        rate_limit_wait_seconds: float = 60,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        report: Callable[[CallReport], None] = lambda _: None,
    ) -> None:
        if (
            not all(
                math.isfinite(value) and value >= 0
                for value in (pace_seconds, retry_wait_seconds, rate_limit_wait_seconds)
            )
            or window_hours <= 0
            or retries < 0
        ):
            raise ValueError(
                "fetch settings must be finite and non-negative; window_hours positive"
            )
        self.http = http
        self.pace_seconds = pace_seconds
        self.window_hours = window_hours
        self.retries = retries
        self.retry_wait_seconds = retry_wait_seconds
        self.rate_limit_wait_seconds = rate_limit_wait_seconds
        self.clock = clock
        self.sleep = sleep
        self.report = report
        self._last_call: float | None = None

    def fetch_week(self, start: datetime, end: datetime) -> list[dict[str, object]]:
        if (
            start.tzinfo is None
            or end.tzinfo is None
            or start.utcoffset() != timedelta(0)
            or end.utcoffset() != timedelta(0)
            or start.microsecond
            or end.microsecond
            or start >= end
        ):
            raise ValueError("expected a non-empty UTC interval at whole-second precision")
        start, end = start.astimezone(UTC), end.astimezone(UTC)
        releases: list[dict[str, object]] = []
        while start < end:
            stop = min(start + timedelta(hours=self.window_hours), end)
            target = f"{start.isoformat()} to {stop.isoformat()}"
            params = {
                "updatedFrom": start.strftime("%Y-%m-%dT%H:%M:%S"),
                "updatedTo": (stop - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%S"),
                "limit": 100,
            }
            url: str | None = BASE + "?" + urlencode(params)
            seen: set[str] = set()
            while url:
                parsed = urlsplit(url)
                if (
                    parsed.scheme != "https"
                    or parsed.netloc != "www.find-tender.service.gov.uk"
                    or parsed.path != "/api/1.0/ocdsReleasePackages"
                    or url in seen
                ):
                    raise FetchError(f"{target}: invalid next page; check the API and try again")
                seen.add(url)
                package = self._get(url, target)
                page = package.get("releases")
                links = package.get("links", {})
                if not isinstance(page, list) or not all(
                    isinstance(item, dict) for item in cast("list[object]", page)
                ):
                    raise FetchError(f"{target}: invalid releases; check the API and try again")
                if not isinstance(links, dict):
                    raise FetchError(f"{target}: invalid links; check the API and try again")
                releases.extend(cast("list[dict[str, object]]", page))
                next_url = cast("dict[str, object]", links).get("next")
                if next_url is not None and (not isinstance(next_url, str) or not next_url):
                    raise FetchError(f"{target}: invalid next page; check the API and try again")
                url = next_url
            start = stop
        return releases

    def fetch_notice(self, notice: str) -> dict[str, object]:
        identifier = notice_id(notice)
        return self._get(f"{BASE}/{identifier}", identifier)

    def _get(self, url: str, target: str) -> dict[str, object]:
        failures = 0
        delay = 0.0
        while True:
            pace = (
                0.0
                if self._last_call is None
                else self.pace_seconds - (self.clock() - self._last_call)
            )
            wait = max(0.0, pace, delay)
            if wait:
                self.sleep(wait)
            self._last_call = self.clock()
            response: Response | None = None
            try:
                response = self.http.get(url)
                status: int | str = response.status
            except TimeoutError:
                status = "timeout"
            except (ConnectionError, OSError):
                status = "connection error"
            self.report(CallReport(target, status, wait))
            if response is not None and 200 <= response.status < 300:
                try:
                    body: object = json.loads(response.body)
                except (ValueError, UnicodeDecodeError):
                    raise FetchError(
                        f"{target}: invalid JSON; check the API and try again"
                    ) from None
                if not isinstance(body, dict):
                    raise FetchError(f"{target}: invalid package; check the API and try again")
                return cast("dict[str, object]", body)
            if status == 429:
                delay = self._retry_after(response, self.rate_limit_wait_seconds)
                continue
            if isinstance(status, str) or 500 <= status < 600:
                if failures < self.retries:
                    delay = self.retry_wait_seconds * (2**failures)
                    if response is not None:
                        delay = max(delay, self._retry_after(response, 0))
                    failures += 1
                    continue
            raise FetchError(f"{target}: last status {status}; check the API and try again")

    @staticmethod
    def _retry_after(response: Response | None, fallback: float) -> float:
        if response is not None:
            for name, value in response.headers.items():
                if name.lower() == "retry-after":
                    try:
                        seconds = int(value)
                        if seconds >= 0:
                            return float(seconds)
                    except ValueError:
                        pass
        return fallback
