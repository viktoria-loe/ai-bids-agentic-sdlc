"""Fetch a complete UK week or individual notices and write datasets."""

import json
import re
import sys
import time
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from datetime import time as midnight
from pathlib import Path
from typing import IO, cast
from zoneinfo import ZoneInfo

from bids.dataset.load import write_records
from bids.dataset.record import TenderRecord
from bids.sources.find_a_tender import CallReport, FindATenderClient, notice_id
from bids.sources.notices import NoticeCounts, map_release, records_for_week

_UK = ZoneInfo("Europe/London")


def _log(log: IO[str], event: str, **fields: object) -> None:
    log.write(json.dumps({"event": event, "time": datetime.now(UTC).isoformat(), **fields}) + "\n")
    log.flush()


def fetch_week(
    week: str,
    client: FindATenderClient,
    *,
    replace: bool,
    run_id: str,
    commit: str,
    runs_dir: Path = Path("runs"),
    weeks_dir: Path = Path("data/weeks"),
) -> int:
    """Fetch, map and atomically write a finished week, logging each call."""
    return _fetch(
        week,
        None,
        client,
        replace=replace,
        run_id=run_id,
        commit=commit,
        runs_dir=runs_dir,
        output_dir=weeks_dir,
    )


def fetch_notices(
    notices: Sequence[str],
    client: FindATenderClient,
    *,
    replace: bool,
    run_id: str,
    commit: str,
    runs_dir: Path = Path("runs"),
    notices_dir: Path = Path("data/notices"),
) -> int:
    """Fetch all notices before atomically writing each one-record file."""
    return _fetch(
        None,
        notices,
        client,
        replace=replace,
        run_id=run_id,
        commit=commit,
        runs_dir=runs_dir,
        output_dir=notices_dir,
    )


def _week_bounds(week: str) -> tuple[datetime, datetime]:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", week):
        raise ValueError("week must be a date in YYYY-MM-DD format")
    try:
        monday = date.fromisoformat(week)
    except ValueError:
        raise ValueError("week must be a valid date in YYYY-MM-DD format") from None
    if monday.weekday() != 0:
        raise ValueError("week must start on a Monday")
    if monday > date.max - timedelta(days=7):
        raise ValueError("week has not finished in UK time")
    start = datetime.combine(monday, midnight.min, tzinfo=_UK)
    end = datetime.combine(monday + timedelta(days=7), midnight.min, tzinfo=_UK)
    if datetime.now(UTC) < end.astimezone(UTC):
        raise ValueError("week has not finished in UK time")
    return start, end


class NoticeRefusal(ValueError):
    """A notice cannot be written; the safe explanation includes its id."""


def _notice_metadata(release: dict[str, object]) -> tuple[datetime, str]:
    containers = [release.get("tender"), release.get("planning")]
    for section in ("awards", "contracts"):
        collection = release.get(section)
        if isinstance(collection, list):
            containers.extend(cast("list[object]", collection))
    matches: list[dict[str, object]] = []
    for container in containers:
        if not isinstance(container, dict):
            continue
        documents = cast("dict[str, object]", container).get("documents")
        if isinstance(documents, list):
            for item in cast("list[object]", documents):
                if isinstance(item, dict):
                    document = cast("dict[str, object]", item)
                    if document.get("id") == release.get("id"):
                        matches.append(document)
    document = next(
        (
            item
            for item in matches
            if isinstance(item.get("noticeType"), str) and cast("str", item["noticeType"]).strip()
        ),
        matches[0] if matches else {},
    )
    published = document.get("datePublished")
    if not isinstance(published, str) or not published.strip():
        published = release.get("date")
    if not isinstance(published, str):
        raise ValueError("release is missing date")
    timestamp = datetime.fromisoformat(published.replace("Z", "+00:00"))
    if timestamp.utcoffset() is None:
        raise ValueError("release publish date must include a UTC offset")
    kind = document.get("noticeType")
    safe_kind = (
        kind if isinstance(kind, str) and re.fullmatch(r"UK[0-9]+", kind) else "no notice type"
    )
    return timestamp.astimezone(UTC), safe_kind


def _notice_records(
    identifiers: list[str], client: FindATenderClient
) -> tuple[list[list[TenderRecord]], NoticeCounts]:
    datasets: list[list[TenderRecord]] = []
    kept: Counter[str] = Counter()
    dropped: Counter[str] = Counter()
    read = 0
    for identifier in identifiers:
        package = client.fetch_notice(identifier)
        releases = package.get("releases")
        if not isinstance(releases, list) or not releases:
            raise ValueError("notice package must contain releases")
        if not all(isinstance(release, dict) for release in cast("list[object]", releases)):
            raise ValueError("notice package must contain releases")
        candidates = cast("list[dict[str, object]]", releases)
        read += len(candidates)
        latest = max(
            candidates,
            key=lambda release: (
                _notice_metadata(release)[0],
                str(release.get("id", "")),
            ),
        )
        kind = _notice_metadata(latest)[1]
        if kind not in {"UK1", "UK2", "UK3", "UK4"}:
            raise NoticeRefusal(f"notice {identifier} has type {kind}; expected UK1 to UK4")
        for release in candidates:
            release_kind = _notice_metadata(release)[1]
            if release_kind in {"UK1", "UK2", "UK3", "UK4"}:
                kept[release_kind] += 1
            else:
                dropped[release_kind] += 1
        datasets.append([map_release(latest)])
    return datasets, NoticeCounts(
        releases_read=read,
        kept_by_type=dict(sorted(kept.items())),
        dropped_by_type=dict(sorted(dropped.items())),
        outside_week=0,
        merged=sum(kept.values()) - len(datasets),
        records=len(datasets),
    )


def _fetch(
    week: str | None,
    notices: Sequence[str] | None,
    client: FindATenderClient,
    *,
    replace: bool,
    run_id: str,
    commit: str,
    runs_dir: Path,
    output_dir: Path,
) -> int:
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True)
    calls = 0
    started = time.monotonic()
    identifiers: list[str] = []
    validation_error: ValueError | None = None
    if week is None:
        try:
            identifiers = list(dict.fromkeys(notice_id(value) for value in notices or []))
            if not identifiers:
                raise ValueError("expected at least one notice")
        except ValueError as error:
            validation_error = error
    with (run_dir / "run.log").open("w", encoding="utf-8") as log:
        _log(
            log,
            "start",
            run_id=run_id,
            command="fetch",
            options=(
                {"week": week, "replace": replace}
                if week is not None
                else {"notice": identifiers, "replace": replace}
            ),
            commit=commit,
        )

        def report(call: CallReport) -> None:
            nonlocal calls
            calls += 1
            _log(
                log,
                "call",
                run_id=run_id,
                target=call.target,
                status=call.status,
                wait_seconds=call.wait_seconds,
            )

        previous_report = client.report
        try:
            bounds: tuple[datetime, datetime] | None = None
            if validation_error is not None:
                raise validation_error
            if week is not None:
                bounds = _week_bounds(week)
                identifiers = [week]
            paths = [output_dir / f"{identifier}.jsonl" for identifier in identifiers]
            existed = any(path.exists() for path in paths)
            if existed and not replace:
                kind = "week" if week is not None else "notice"
                raise ValueError(f"{kind} file already exists; use --replace to replace it")
            client.report = report
            if bounds is not None:
                start, end = bounds
                releases = client.fetch_week(start.astimezone(UTC), end.astimezone(UTC))
                result = records_for_week(releases, start.date())
                datasets, counts = [result.records], result.counts
            else:
                datasets, counts = _notice_records(identifiers, client)
            for path, records in zip(paths, datasets, strict=True):
                write_records(path, records)
            elapsed = time.monotonic() - started
            _log(
                log,
                "end",
                run_id=run_id,
                calls=calls,
                seconds=elapsed,
                releases_read=counts.releases_read,
                kept_by_type=counts.kept_by_type,
                dropped_by_type=counts.dropped_by_type,
                outside_week=counts.outside_week,
                merged=counts.merged,
                written=counts.records,
            )
        except Exception as error:
            _log(
                log,
                "failed",
                run_id=run_id,
                calls=calls,
                seconds=time.monotonic() - started,
                error=repr(error),
            )
            if isinstance(error, NoticeRefusal) or calls == 0 and isinstance(error, ValueError):
                print(f"bids fetch: {error}", file=sys.stderr)
            else:
                print(
                    f"bids fetch: run {run_id} failed ({type(error).__name__}); "
                    f"the full error is in {run_dir / 'run.log'}",
                    file=sys.stderr,
                )
            return 1
        finally:
            client.report = previous_report
    if existed:
        kind = "week" if week is not None else "notice"
        print(f"Warning: earlier runs on this {kind} may no longer rescore or compare.")
    print(
        f"Run {run_id}: {calls} calls, {elapsed:.2f} seconds, "
        f"{counts.releases_read} releases read, "
        f"kept by type {json.dumps(counts.kept_by_type, sort_keys=True)}, "
        f"dropped by type {json.dumps(counts.dropped_by_type, sort_keys=True)}, "
        f"{counts.outside_week} outside the week, {counts.merged} merged, "
        f"{counts.records} written"
    )
    return 0
