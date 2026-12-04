"""The tender record: one line of a set (record 0003, glossary).

Each set in `data/` is a JSONL file with one record per line. The JSON keys are
the field names below. Labels and label groups are record 0009's.
"""

from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import date
from typing import Literal, cast, get_args

Label = Literal["Yes", "Maybe", "No", "Fit but not bid"]
LabelGroup = Literal["bid-on", "no-bid", "wrong-ask"]

LABELS: tuple[Label, ...] = get_args(Label)
LABEL_GROUPS: tuple[LabelGroup, ...] = get_args(LabelGroup)


@dataclass(frozen=True, slots=True, kw_only=True)
class TenderRecord:
    """One notice, as the assessor and the evaluations see it."""

    id: str
    source: str
    title: str
    url: str | None = None
    buyer: str | None = None
    description: str | None = None
    cpv_codes: tuple[str, ...] = ()
    value: float | None = None
    """Estimated value in pounds, as the notice gives it."""
    deadline: date | None = None
    notice_type: str | None = None
    """The source's notice type, such as Find a Tender's UK4."""
    document_paths: tuple[str, ...] = ()
    """The notice's documents, relative to `data/`."""
    label: Label | None = None
    label_reason: str | None = None
    label_group: LabelGroup | None = None
    labeller: str | None = None
    labelled_on: date | None = None


class RecordError(ValueError):
    """A mapping that is not a valid tender record."""


_FIELDS = frozenset(field.name for field in fields(TenderRecord))


def record_from_dict(data: Mapping[str, object]) -> TenderRecord:
    """Check a decoded JSON object and build the record from it."""
    unknown = sorted(set(data) - _FIELDS)
    if unknown:
        raise RecordError(f'unknown field "{unknown[0]}"')
    return TenderRecord(
        id=_required_text(data, "id"),
        source=_required_text(data, "source"),
        title=_required_text(data, "title"),
        url=_optional_text(data, "url"),
        buyer=_optional_text(data, "buyer"),
        description=_optional_text(data, "description"),
        cpv_codes=_text_list(data, "cpv_codes"),
        value=_number(data, "value"),
        deadline=_date(data, "deadline"),
        notice_type=_optional_text(data, "notice_type"),
        document_paths=_text_list(data, "document_paths"),
        label=_label(data),
        label_reason=_optional_text(data, "label_reason"),
        label_group=_label_group(data),
        labeller=_optional_text(data, "labeller"),
        labelled_on=_date(data, "labelled_on"),
    )


def _required_text(data: Mapping[str, object], name: str) -> str:
    value = _optional_text(data, name)
    if value is None or not value.strip():
        raise RecordError(f'missing "{name}"')
    return value


def _optional_text(data: Mapping[str, object], name: str) -> str | None:
    value = data.get(name)
    if value is None or isinstance(value, str):
        return value
    raise RecordError(f'"{name}" must be text')


def _text_list(data: Mapping[str, object], name: str) -> tuple[str, ...]:
    value = data.get(name)
    if value is None:
        return ()
    if isinstance(value, list):
        items = cast("list[object]", value)
        texts = tuple(item for item in items if isinstance(item, str))
        if len(texts) == len(items):
            return texts
    raise RecordError(f'"{name}" must be a list of text')


def _number(data: Mapping[str, object], name: str) -> float | None:
    value = data.get(name)
    if value is None:
        return None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    raise RecordError(f'"{name}" must be a number')


def _date(data: Mapping[str, object], name: str) -> date | None:
    value = data.get(name)
    if value is None:
        return None
    if isinstance(value, str) and len(value) == len("YYYY-MM-DD"):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise RecordError(f'"{name}" must be a date, YYYY-MM-DD')


def _label(data: Mapping[str, object]) -> Label | None:
    value = data.get("label")
    if value is None:
        return None
    for label in LABELS:
        if value == label:
            return label
    raise RecordError(f'"label" must be one of {", ".join(LABELS)}')


def _label_group(data: Mapping[str, object]) -> LabelGroup | None:
    value = data.get("label_group")
    if value is None:
        return None
    for group in LABEL_GROUPS:
        if value == group:
            return group
    raise RecordError(f'"label_group" must be one of {", ".join(LABEL_GROUPS)}')
