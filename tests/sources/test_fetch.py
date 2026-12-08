"""Week fetch orchestration with synthetic releases and no network."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import bids.sources.fetch as fetch_module
from bids.cli import main
from bids.dataset.load import load_records
from bids.sources.find_a_tender import CallReport, FetchError, FindATenderClient
from bids.sources.http import Response


class NoHttp:
    def get(self, url: str) -> Response:
        raise AssertionError("network must not be used")


def release(number: int, published: str, kind: str, title: str) -> dict[str, Any]:
    notice = f"{number:06}-2026"
    return {
        "id": notice,
        "ocid": f"synthetic-{number}",
        "date": published,
        "buyer": {"name": "Synthetic buyer"},
        "tender": {
            "title": title,
            "description": "Synthetic description",
            "documents": [{"id": notice, "datePublished": published, "noticeType": kind}],
        },
    }


class FakeClient(FindATenderClient):
    def __init__(self, *, fail: bool = False) -> None:
        super().__init__(NoHttp())
        self.calls: list[tuple[datetime, datetime]] = []
        self.fail = fail

    def fetch_week(self, start: datetime, end: datetime) -> list[dict[str, object]]:
        self.calls.append((start, end))
        self.report(CallReport(f"{start.isoformat()} to {end.isoformat()}", 200, 0.0))
        if self.fail:
            self.report(CallReport("second window", 503, 10.0))
            raise FetchError("synthetic upstream failure")
        return [
            release(1, "2026-03-23T12:00:00Z", "UK4", "Synthetic title one"),
            release(2, "2026-03-24T12:00:00Z", "UK6", "Synthetic title two"),
            release(3, "2026-03-30T00:00:00Z", "UK4", "Synthetic title three"),
            release(4, "2026-03-25T12:00:00Z", "UK4", "Synthetic title one"),
        ]


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def log_entries(workdir: Path) -> list[dict[str, Any]]:
    (run_dir,) = (workdir / "runs").iterdir()
    return [
        json.loads(line) for line in (run_dir / "run.log").read_text(encoding="utf-8").splitlines()
    ]


def test_fetch_maps_a_finished_dst_week_and_logs_counts(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    client = FakeClient()
    assert main(["fetch", "--week", "2026-03-23"], fetch_client=client) == 0
    assert client.calls == [
        (datetime(2026, 3, 23, tzinfo=UTC), datetime(2026, 3, 29, 23, tzinfo=UTC))
    ]
    records = load_records(workdir / "data/weeks/2026-03-23.jsonl")
    assert [record.id for record in records] == ["synthetic-4"]
    start, call, end = log_entries(workdir)
    assert start["command"] == "fetch"
    assert start["options"] == {"week": "2026-03-23", "replace": False}
    assert start["commit"]
    assert call["status"] == 200 and call["wait_seconds"] == 0
    assert call["target"] == "2026-03-23T00:00:00+00:00 to 2026-03-29T23:00:00+00:00"
    assert end["calls"] == 1
    assert end["releases_read"] == 4
    assert end["kept_by_type"] == {"UK4": 2}
    assert end["dropped_by_type"] == {"UK6": 1}
    assert end["outside_week"] == 1
    assert end["merged"] == end["written"] == 1
    assert end["releases_read"] == (
        sum(end["kept_by_type"].values())
        + sum(end["dropped_by_type"].values())
        + end["outside_week"]
    )
    output = capsys.readouterr()
    assert start["run_id"] in output.out
    for text in ("Synthetic title one", "Synthetic title two", "Synthetic description"):
        assert text not in output.out + output.err
        assert text not in json.dumps([start, call, end])


@pytest.mark.parametrize("week", ["bad", "2026-03-24", "9998-12-28", "9999-12-27"])
def test_invalid_or_unfinished_week_is_refused_before_any_call(
    workdir: Path, capsys: pytest.CaptureFixture[str], week: str
) -> None:
    client = FakeClient()
    assert main(["fetch", "--week", week], fetch_client=client) == 1
    assert not client.calls
    output = capsys.readouterr()
    assert len((output.out + output.err).splitlines()) == 1
    assert not (workdir / "data/weeks").exists()


def test_existing_week_requires_replace_and_warns(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = workdir / "data/weeks/2026-03-23.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("original\n", encoding="utf-8")
    client = FakeClient()
    assert main(["fetch", "--week", "2026-03-23"], fetch_client=client) == 1
    assert not client.calls and path.read_text(encoding="utf-8") == "original\n"
    output = capsys.readouterr()
    assert len((output.out + output.err).splitlines()) == 1
    assert "--replace" in output.err
    assert main(["fetch", "--week", "2026-03-23", "--replace"], fetch_client=client) == 0
    output = capsys.readouterr()
    assert "earlier runs" in output.out + output.err
    assert "rescore or compare" in output.out + output.err
    assert [record.id for record in load_records(path)] == ["synthetic-4"]


@pytest.mark.parametrize("existing", [False, True])
def test_failed_fetch_logs_error_and_never_changes_week(
    workdir: Path, capsys: pytest.CaptureFixture[str], existing: bool
) -> None:
    path = workdir / "data/weeks/2026-03-23.jsonl"
    if existing:
        path.parent.mkdir(parents=True)
        path.write_text("original\n", encoding="utf-8")
    client = FakeClient(fail=True)
    args = ["fetch", "--week", "2026-03-23"]
    if existing:
        args.append("--replace")
    assert main(args, fetch_client=client) == 1
    if existing:
        assert path.read_text(encoding="utf-8") == "original\n"
    else:
        assert not path.exists()
    entries = log_entries(workdir)
    assert [entry["event"] for entry in entries] == ["start", "call", "call", "failed"]
    assert "synthetic upstream failure" in entries[-1]["error"]
    assert entries[-1]["calls"] == 2
    output = capsys.readouterr()
    assert len(output.err.splitlines()) == 1


@pytest.mark.parametrize(
    ("instant", "expected"),
    [
        (datetime(2026, 3, 29, 22, 59, 59, tzinfo=UTC), 1),
        (datetime(2026, 3, 29, 23, 0, 0, tzinfo=UTC), 0),
    ],
)
def test_week_finishes_at_monday_midnight_in_london(
    workdir: Path,
    monkeypatch: pytest.MonkeyPatch,
    instant: datetime,
    expected: int,
) -> None:
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return instant.astimezone(tz)

    monkeypatch.setattr(fetch_module, "datetime", FixedDatetime)
    client = FakeClient()
    assert main(["fetch", "--week", "2026-03-23"], fetch_client=client) == expected
    assert len(client.calls) == (expected == 0)


def test_real_client_reports_all_calls_to_the_fetch_log(workdir: Path) -> None:
    class FakeHttp:
        def __init__(self) -> None:
            self.calls = 0

        def get(self, url: str) -> Response:
            self.calls += 1
            return Response(200, {}, b'{"releases": [], "links": {}}')

    http = FakeHttp()
    client = FindATenderClient(http, pace_seconds=0)
    assert main(["fetch", "--week", "2026-03-23"], fetch_client=client) == 0
    entries = log_entries(workdir)
    calls = [entry for entry in entries if entry["event"] == "call"]
    assert http.calls == len(calls) == entries[-1]["calls"] == 28
    assert all(call["status"] == 200 and call["wait_seconds"] == 0 for call in calls)
    assert load_records(workdir / "data/weeks/2026-03-23.jsonl") == []
