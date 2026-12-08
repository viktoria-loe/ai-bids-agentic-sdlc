"""Turn Find a Tender OCDS releases into tender records."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import cast
from urllib.parse import quote
from zoneinfo import ZoneInfo

from bids.dataset.record import TenderRecord

_OPPORTUNITY_TYPES = frozenset({"UK1", "UK2", "UK3", "UK4"})
_UK = ZoneInfo("Europe/London")


@dataclass(frozen=True, slots=True)
class NoticeCounts:
    """Counts for the input and the releases published in the requested week."""

    releases_read: int
    kept_by_type: dict[str, int]
    dropped_by_type: dict[str, int]
    outside_week: int
    merged: int
    records: int


@dataclass(frozen=True, slots=True)
class NoticeResult:
    records: list[TenderRecord]
    counts: NoticeCounts


def _object(value: object) -> Mapping[str, object]:
    if isinstance(value, dict):
        return cast("dict[str, object]", value)
    return {}


def _objects(value: object) -> list[Mapping[str, object]]:
    if isinstance(value, list):
        return [_object(item) for item in cast("list[object]", value)]
    return []


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _required(value: object, field: str) -> str:
    text = _text(value)
    if text is None:
        raise ValueError(f"release is missing {field}")
    return text


def _document(release: Mapping[str, object]) -> Mapping[str, object]:
    notice_id = _required(release.get("id"), "id")
    containers = [
        _object(release.get("tender")),
        _object(release.get("planning")),
        *_objects(release.get("awards")),
        *_objects(release.get("contracts")),
    ]
    fallback: Mapping[str, object] = {}
    for container in containers:
        for document in _objects(container.get("documents")):
            if document.get("id") == notice_id:
                if _text(document.get("noticeType")) is not None:
                    return document
                if not fallback:
                    fallback = document
    return fallback


def _published(release: Mapping[str, object], document: Mapping[str, object]) -> datetime:
    value = _text(document.get("datePublished")) or _required(release.get("date"), "date")
    timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if timestamp.utcoffset() is None:
        raise ValueError("release publish date must include a UTC offset")
    return timestamp.astimezone(UTC)


def _description(tender: Mapping[str, object]) -> str | None:
    paragraphs: list[str] = []
    description = _text(tender.get("description"))
    if description:
        paragraphs.append(description)
    for number, lot in enumerate(_objects(tender.get("lots")), start=1):
        title = _text(lot.get("title")) or ""
        lot_description = _text(lot.get("description"))
        paragraph = f"Lot {number}: {title}".rstrip()
        if lot_description:
            paragraph += f"\n{lot_description}"
        paragraphs.append(paragraph)
    return "\n\n".join(paragraphs) or None


def _cpv_codes(tender: Mapping[str, object]) -> tuple[str, ...]:
    classifications = [_object(tender.get("classification"))]
    for item in _objects(tender.get("items")):
        classifications.extend(_objects(item.get("additionalClassifications")))
    return tuple(
        dict.fromkeys(
            code
            for classification in classifications
            if classification.get("scheme") == "CPV"
            if (code := _text(classification.get("id"))) is not None
        )
    )


def map_release(release: Mapping[str, object]) -> TenderRecord:
    """Map one release without selection or a week filter."""
    tender = _object(release.get("tender"))
    document = _document(release)
    value = _object(tender.get("value"))
    amount = value.get("amount")
    deadline = _text(_object(tender.get("tenderPeriod")).get("endDate"))
    notice_id = _required(release.get("id"), "id")
    return TenderRecord(
        id=_required(release.get("ocid"), "ocid"),
        source="find-a-tender",
        title=_required(tender.get("title"), "tender.title"),
        buyer=_text(_object(release.get("buyer")).get("name")),
        description=_description(tender),
        cpv_codes=_cpv_codes(tender),
        value=(
            float(amount)
            if value.get("currency") == "GBP"
            and isinstance(amount, int | float)
            and not isinstance(amount, bool)
            else None
        ),
        deadline=date.fromisoformat(deadline[:10]) if deadline else None,
        url=f"https://www.find-tender.service.gov.uk/Notice/{quote(notice_id, safe='')}",
        notice_type=_text(document.get("noticeType")),
    )


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def records_for_week(releases: Iterable[Mapping[str, object]], monday: date) -> NoticeResult:
    """Select a UK week, count types, then merge by ocid and exact buyer/title.

    Type counts describe releases in the week before merging; outside_week
    counts all releases outside it regardless of type. Merged counts every
    eligible release removed by either deduplication step.
    """
    if monday.weekday() != 0:
        raise ValueError("week must start on a Monday")
    read = 0
    outside_week = 0
    kept: Counter[str] = Counter()
    dropped: Counter[str] = Counter()
    by_id: dict[str, tuple[datetime, str, TenderRecord]] = {}
    for release in releases:
        read += 1
        document = _document(release)
        published = _published(release, document)
        if not monday <= published.astimezone(_UK).date() < monday + timedelta(days=7):
            outside_week += 1
            continue
        notice_type = _text(document.get("noticeType")) or "no notice type"
        if notice_type not in _OPPORTUNITY_TYPES:
            dropped[notice_type] += 1
            continue
        kept[notice_type] += 1
        record = map_release(release)
        candidate = (published, _required(release.get("id"), "id"), record)
        previous = by_id.get(record.id)
        if previous is None or candidate[:2] > previous[:2]:
            by_id[record.id] = candidate

    by_name: dict[tuple[str, str], tuple[datetime, str, TenderRecord]] = {}
    selected: list[tuple[datetime, str, TenderRecord]] = []
    for candidate in by_id.values():
        published, notice_id, record = candidate
        buyer = _normalize(record.buyer or "")
        title = _normalize(record.title)
        if not buyer or not title:
            selected.append(candidate)
            continue
        key = (buyer, title)
        previous = by_name.get(key)
        if previous is None or (published, record.id, notice_id) > (
            previous[0],
            previous[2].id,
            previous[1],
        ):
            by_name[key] = candidate
    selected.extend(by_name.values())
    selected.sort(key=lambda candidate: (candidate[0], candidate[2].id))
    records = [candidate[2] for candidate in selected]
    return NoticeResult(
        records=records,
        counts=NoticeCounts(
            releases_read=read,
            kept_by_type=dict(sorted(kept.items())),
            dropped_by_type=dict(sorted(dropped.items())),
            outside_week=outside_week,
            merged=sum(kept.values()) - len(records),
            records=len(records),
        ),
    )
