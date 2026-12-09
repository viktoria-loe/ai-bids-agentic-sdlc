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


class NoticeClient(FindATenderClient):
    def __init__(self, *, kind: str = "UK4", fail: bool = False) -> None:
        super().__init__(NoHttp())
        self.calls: list[str] = []
        self.kind = kind
        self.fail = fail

    def fetch_notice(self, notice: str) -> dict[str, object]:
        assert not Path("data/notices/000001-2026.jsonl").exists()
        self.calls.append(notice)
        self.report(CallReport(notice, 503 if self.fail else 200, 10.0))
        if self.fail and len(self.calls) == 2:
            raise FetchError("synthetic upstream failure")
        number = int(notice[:6])
        return {
            "releases": [
                release(number, "2026-03-25T12:00:00Z", self.kind, "Synthetic latest"),
                release(number, "2026-03-24T12:00:00Z", "UK3", "Synthetic older"),
            ]
        }


@pytest.mark.parametrize("kind", ["UK1", "UK2", "UK3", "UK4"])
def test_fetches_two_notices_and_keeps_latest_release(
    workdir: Path, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    client = NoticeClient(kind=kind)
    previous_report = client.report
    assert (
        main(
            [
                "fetch",
                "--notice",
                "https://www.find-tender.service.gov.uk/Notice/000001-2026",
                "000002-2026",
            ],
            fetch_client=client,
        )
        == 0
    )
    assert client.calls == ["000001-2026", "000002-2026"]
    assert client.report is previous_report
    for number in (1, 2):
        path = workdir / f"data/notices/{number:06}-2026.jsonl"
        (record,) = load_records(path)
        assert record.id == f"synthetic-{number}"
        assert record.title == "Synthetic latest" and record.notice_type == kind
    entries = log_entries(workdir)
    assert entries[0]["options"] == {"notice": ["000001-2026", "000002-2026"], "replace": False}
    assert entries[-1]["calls"] == entries[-1]["written"] == 2
    assert entries[-1]["releases_read"] == 4
    expected_counts = {"UK3": 2}
    expected_counts[kind] = expected_counts.get(kind, 0) + 2
    assert entries[-1]["kept_by_type"] == expected_counts
    assert entries[-1]["merged"] == 2
    assert [entry["wait_seconds"] for entry in entries if entry["event"] == "call"] == [10, 10]
    output = capsys.readouterr()
    assert len(output.out.splitlines()) == 1
    assert "Synthetic" not in output.out + output.err + json.dumps(entries)


@pytest.mark.parametrize(
    "notice",
    [
        "bad",
        "../000001-2026",
        "https://example.com/Notice/000001-2026",
        "https://www.find-tender.service.gov.uk/Notice/000001-2026?token=secret",
    ],
)
def test_bad_notice_refuses_all_inputs_before_any_call(
    workdir: Path, capsys: pytest.CaptureFixture[str], notice: str
) -> None:
    client = NoticeClient()
    assert main(["fetch", "--notice", "000001-2026", notice], fetch_client=client) == 1
    assert not client.calls
    output = capsys.readouterr()
    assert len(output.err.splitlines()) == 1
    assert notice not in output.err + json.dumps(log_entries(workdir))
    assert not (workdir / "data/notices").exists()


@pytest.mark.parametrize("kind", ["UK5", "UK6", "UK7", "UK10"])
def test_non_opportunity_notice_is_refused_with_id_and_type(
    workdir: Path, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    assert main(["fetch", "--notice", "000001-2026"], fetch_client=NoticeClient(kind=kind)) == 1
    output = capsys.readouterr()
    assert len(output.err.splitlines()) == 1
    assert "000001-2026" in output.err and kind in output.err
    assert "Synthetic" not in output.err
    assert not (workdir / "data/notices").exists()


def test_existing_notice_requires_replace_and_warns(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = workdir / "data/notices/000002-2026.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("original\n", encoding="utf-8")
    client = NoticeClient()
    args = ["fetch", "--notice", "000001-2026", "000002-2026"]
    assert main(args, fetch_client=client) == 1
    assert not client.calls
    assert path.read_text(encoding="utf-8") == "original\n"
    output = capsys.readouterr()
    assert "--replace" in output.err and len(output.err.splitlines()) == 1
    assert main([*args, "--replace"], fetch_client=client) == 0
    assert "earlier runs" in capsys.readouterr().out
    assert load_records(path)[0].id == "synthetic-2"


@pytest.mark.parametrize("existing", [False, True])
def test_failed_second_notice_writes_nothing(
    workdir: Path, capsys: pytest.CaptureFixture[str], existing: bool
) -> None:
    path = workdir / "data/notices/000002-2026.jsonl"
    if existing:
        path.parent.mkdir(parents=True)
        path.write_text("original\n", encoding="utf-8")
    client = NoticeClient(fail=True)
    assert (
        main(["fetch", "--notice", "000001-2026", "000002-2026", "--replace"], fetch_client=client)
        == 1
    )
    assert not (workdir / "data/notices/000001-2026.jsonl").exists()
    assert path.read_text(encoding="utf-8") == "original\n" if existing else not path.exists()
    assert log_entries(workdir)[-1]["event"] == "failed"
    assert client.report is not None
    assert len(capsys.readouterr().err.splitlines()) == 1


class PackageHttp:
    def __init__(self, packages: list[object]) -> None:
        self.packages = iter(packages)

    def get(self, url: str) -> Response:
        return Response(200, {}, json.dumps(next(self.packages)).encode())


@pytest.mark.parametrize("releases", [None, [], {}, [None], ["invalid"]])
def test_malformed_second_package_writes_no_notice(workdir: Path, releases: object) -> None:
    client = FindATenderClient(
        PackageHttp(
            [
                {"releases": [release(1, "2026-03-23T12:00:00Z", "UK4", "Synthetic")]},
                {"releases": releases},
            ]
        ),
        pace_seconds=0,
    )
    assert main(["fetch", "--notice", "000001-2026", "000002-2026"], fetch_client=client) == 1
    assert not (workdir / "data/notices").exists()


@pytest.mark.parametrize("section", ["planning", "awards", "contracts"])
def test_award_without_tender_title_is_refused_by_its_matching_document(
    workdir: Path, capsys: pytest.CaptureFixture[str], section: str
) -> None:
    notice: dict[str, object] = {
        "id": "000001-2026",
        "ocid": "synthetic-1",
        "date": "2026-03-23T12:00:00Z",
        "tender": {"documents": [{"id": "000001-2026"}]},
    }
    container = {"documents": [{"id": "000001-2026", "noticeType": "UK6"}]}
    notice[section] = container if section == "planning" else [container]
    client = FindATenderClient(PackageHttp([{"releases": [notice]}]))
    assert main(["fetch", "--notice", "000001-2026"], fetch_client=client) == 1
    assert "notice 000001-2026 has type UK6" in capsys.readouterr().err
    assert not (workdir / "data/notices").exists()


def test_latest_notice_uses_document_publish_instant_and_offsets(workdir: Path) -> None:
    older = release(1, "2026-03-23T12:00:00Z", "UK3", "Synthetic older")
    latest = release(2, "2026-03-23T13:01:00+01:00", "UK4", "Synthetic latest")
    latest["date"] = "2026-03-23T11:00:00Z"
    client = FindATenderClient(PackageHttp([{"releases": [latest, older]}]))
    assert main(["fetch", "--notice", "000001-2026"], fetch_client=client) == 0
    assert load_records(workdir / "data/notices/000001-2026.jsonl")[0].id == "synthetic-2"


def test_repeated_notice_link_and_id_write_one_file(workdir: Path) -> None:
    client = NoticeClient()
    assert (
        main(
            [
                "fetch",
                "--notice",
                "000001-2026",
                "https://www.find-tender.service.gov.uk/Notice/000001-2026",
            ],
            fetch_client=client,
        )
        == 0
    )
    assert client.calls == ["000001-2026"]
    assert log_entries(workdir)[-1]["written"] == 1


def test_notice_pace_and_retry_waits_are_logged_by_the_real_client(workdir: Path) -> None:
    now = 0.0
    waits: list[float] = []

    def sleep(seconds: float) -> None:
        nonlocal now
        waits.append(seconds)
        now += seconds

    class Http:
        def __init__(self) -> None:
            self.statuses = iter([429, 503, 200, 200])

        def get(self, url: str) -> Response:
            status = next(self.statuses)
            number = int(url.rsplit("/", 1)[-1][:6])
            package = {"releases": [release(number, "2026-03-23T12:00:00Z", "UK4", "Synthetic")]}
            return Response(
                status,
                {"Retry-After": "17"} if status == 429 else {},
                json.dumps(package).encode(),
            )

    client = FindATenderClient(Http(), clock=lambda: now, sleep=sleep)
    assert main(["fetch", "--notice", "000001-2026", "000002-2026"], fetch_client=client) == 0
    calls = [entry for entry in log_entries(workdir) if entry["event"] == "call"]
    assert waits == [17, 10, 10]
    assert [entry["status"] for entry in calls] == [429, 503, 200, 200]
    assert [entry["wait_seconds"] for entry in calls] == [0, 17, 10, 10]
    assert log_entries(workdir)[-1]["calls"] == 4


def test_procurement_id_can_fetch_a_notice(workdir: Path) -> None:
    client = FindATenderClient(
        PackageHttp([{"releases": [release(1, "2026-03-23T12:00:00Z", "UK4", "Synthetic")]}])
    )
    assert main(["fetch", "--notice", "ocds-h6vhtk-abcdef"], fetch_client=client) == 0
    assert load_records(workdir / "data/notices/ocds-h6vhtk-abcdef.jsonl")[0].id == "synthetic-1"


def test_retry_exhaustion_on_second_notice_writes_nothing(workdir: Path) -> None:
    waits: list[float] = []

    class Http:
        def get(self, url: str) -> Response:
            status = 200 if url.endswith("/000001-2026") else 503
            package = {"releases": [release(1, "2026-03-23T12:00:00Z", "UK4", "Synthetic")]}
            return Response(status, {}, json.dumps(package).encode())

    client = FindATenderClient(Http(), pace_seconds=0, sleep=waits.append)
    assert main(["fetch", "--notice", "000001-2026", "000002-2026"], fetch_client=client) == 1
    assert waits == [10, 20, 40]
    assert log_entries(workdir)[-1]["calls"] == 5
    assert not (workdir / "data/notices").exists()
