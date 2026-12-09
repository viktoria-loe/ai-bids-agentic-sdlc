"""One `bids assess` run: filter, caps, verdicts and the run log (records 0005, #30)."""

import csv
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bids.assess.assessor import Assessment
from bids.assess.config import Caps, Price, RuleFilterSettings
from bids.assess.fake import DEFAULT_ANSWER, FakeAssessor
from bids.assess.run import RUN_LOG_KEYS, RunResult, new_run_id, run_assess
from bids.dataset.record import TenderRecord

RULES = RuleFilterSettings(cpv_prefixes=("72",), team_words=("AI",))
PRICE = Price(input_per_million_gbp=1.0, output_per_million_gbp=5.0)
# The fake uses 1,000 tokens in and 200 out: 0.001 + 0.001 = £0.002 a notice.
NOTICE_COST = 0.002


def kept(n: int) -> TenderRecord:
    return TenderRecord(
        id=f"kept-{n}", source="fixture", title="Data work", cpv_codes=("72000000",)
    )


def dropped(n: int) -> TenderRecord:
    return TenderRecord(id=f"dropped-{n}", source="fixture", title="Roof works")


def run(
    tmp_path: Path,
    records: list[TenderRecord],
    *,
    assessor: FakeAssessor | None = None,
    caps: Caps | None = None,
    sample_turned_down: int = 10,
    sample_seed: str | None = None,
) -> RunResult:
    return run_assess(
        records,
        assessor or FakeAssessor(),
        caps=caps or Caps(max_notices=100, max_cost_gbp=10.0),
        rule_filter=RULES,
        price=PRICE,
        runs_dir=tmp_path / "runs",
        run_id="20261207T100000Z-abcd",
        sample_turned_down=sample_turned_down,
        sample_seed=sample_seed,
        options={"file": "notices.jsonl", "deployment": "test-deployment"},
        commit="abc1234",
    )


def verdict_lines(result: RunResult) -> list[dict[str, object]]:
    lines = (result.run_dir / "verdicts.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def log_entries(result: RunResult) -> list[dict[str, object]]:
    lines = (result.run_dir / "run.log").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_writes_one_verdict_line_per_notice(tmp_path: Path) -> None:
    result = run(tmp_path, [kept(1), dropped(1), kept(2)])

    assert result.run_dir == tmp_path / "runs" / "20261207T100000Z-abcd"
    assert verdict_lines(result) == [
        {"id": "kept-1", **json.loads(DEFAULT_ANSWER)},
        {"id": "dropped-1", "verdict": "No", "score": 0, "reasons": ["rule filter"]},
        {"id": "kept-2", **json.loads(DEFAULT_ANSWER)},
    ]
    assert (result.read, result.kept, result.assessed, result.errors) == (3, 2, 2, 0)
    assert result.stopped_by is None


def test_writes_excel_csv_for_every_reached_notice(tmp_path: Path) -> None:
    record = TenderRecord(
        id="kept-1",
        source="fixture",
        title="Café £1",
        buyer="École",
        url="https://example.org",
        cpv_codes=("72000000",),
    )
    result = run(
        tmp_path,
        [record, dropped(1), kept(2), kept(3)],
        assessor=FakeAssessor(answers={"kept-2": "bad output"}),
        caps=Caps(max_notices=2, max_cost_gbp=10),
    )

    path = result.run_dir / "to-label.csv"
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
    assert reader.fieldnames == [
        "id",
        "title",
        "buyer",
        "url",
        "verdict",
        "score",
        "reasons",
        "label",
        "label_reason",
        "label_group",
        "labeller",
        "sample",
    ]
    assert [row["id"] for row in rows] == ["kept-1", "dropped-1", "kept-2"]
    assert [row["verdict"] for row in rows] == ["Yes", "No", "error"]
    assert rows[0]["title"] == "Café £1"
    assert rows[0]["buyer"] == "École"
    assert rows[0]["url"] == "https://example.org"
    assert rows[1]["reasons"] == "rule filter"
    assert rows[2]["score"] == ""
    assert all(
        not row[field]
        for row in rows
        for field in ("label", "label_reason", "label_group", "labeller")
    )


def sample_rows(result: RunResult) -> list[dict[str, str]]:
    with (result.run_dir / "to-label.csv").open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def test_sample_is_bounded_and_only_marks_turned_down_rows(tmp_path: Path) -> None:
    answers = {
        "kept-1": json.dumps({**json.loads(DEFAULT_ANSWER), "verdict": "No", "score": 10}),
        "kept-2": json.dumps({**json.loads(DEFAULT_ANSWER), "verdict": "Maybe", "score": 50}),
        "kept-3": "bad output",
    }
    records = [kept(1), kept(2), kept(3), kept(4), *(dropped(n) for n in range(10))]
    rows = sample_rows(
        run(tmp_path, records, assessor=FakeAssessor(answers=answers), sample_turned_down=2)
    )

    assert sum(row["sample"] == "yes" for row in rows) == 2
    assert all(row["sample"] in ("", "yes") for row in rows)
    assert all(not row["sample"] for row in rows if row["verdict"] != "No")


def test_sample_marks_all_turned_down_when_fewer_than_configured(tmp_path: Path) -> None:
    answer = json.dumps({**json.loads(DEFAULT_ANSWER), "verdict": "No", "score": 10})
    result = run(
        tmp_path,
        [kept(1), dropped(1)],
        assessor=FakeAssessor(answers={"kept-1": answer}),
        sample_turned_down=10,
    )

    assert [row["sample"] for row in sample_rows(result)] == ["yes", "yes"]


def test_same_run_id_marks_same_random_rows(tmp_path: Path) -> None:
    records = [dropped(n) for n in range(30)]
    first = sample_rows(run(tmp_path / "first", records, sample_turned_down=10))
    second = sample_rows(run(tmp_path / "second", records, sample_turned_down=10))

    assert [row["id"] for row in first if row["sample"] == "yes"] == [
        row["id"] for row in second if row["sample"] == "yes"
    ]
    assert sum(row["sample"] == "yes" for row in first) == 10


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r"])
def test_csv_escapes_spreadsheet_formula_text(tmp_path: Path, prefix: str) -> None:
    record = TenderRecord(
        id=f"{prefix}id",
        source="fixture",
        title=f"{prefix}title",
        buyer=f"{prefix}buyer",
        url=f"{prefix}url",
        cpv_codes=("72000000",),
    )
    answer = json.dumps({**json.loads(DEFAULT_ANSWER), "fit": [f"{prefix}reason"]})
    result = run(tmp_path, [record], assessor=FakeAssessor(answers={record.id: answer}))

    with (result.run_dir / "to-label.csv").open(encoding="utf-8-sig", newline="") as file:
        (row,) = list(csv.DictReader(file))
    for column, value in (
        ("id", record.id),
        ("title", record.title),
        ("buyer", record.buyer),
        ("url", record.url),
    ):
        assert row[column] == f"'{value}"
    assert row["reasons"] == f"Fit: {prefix}reason"
    assert verdict_lines(result)[0]["id"] == record.id


def test_csv_escapes_fields_for_filtered_and_error_verdicts(tmp_path: Path) -> None:
    class ErrorAssessor(FakeAssessor):
        def assess(self, record: TenderRecord) -> Assessment:
            return Assessment(output=None, error="=synthetic error", tokens_in=0, tokens_out=0)

    filtered = TenderRecord(id="filtered", source="fixture", title="+filtered")
    failed = TenderRecord(id="failed", source="fixture", title="@failed", cpv_codes=("72000000",))
    result = run(tmp_path, [filtered, failed], assessor=ErrorAssessor())
    with (result.run_dir / "to-label.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert rows[0]["title"] == "'+filtered"
    assert rows[1]["title"] == "'@failed"
    assert rows[1]["reasons"] == "'=synthetic error"


def test_the_rule_filter_drops_without_calling_the_model(tmp_path: Path) -> None:
    fake = FakeAssessor()

    run(tmp_path, [dropped(1), kept(1), dropped(2)], assessor=fake)

    assert fake.calls == ["kept-1"]


@pytest.mark.parametrize("answer", ["I think Yes", '{"verdict": "Yes", "score": 80}'])
def test_output_that_does_not_fit_is_an_error_and_the_run_carries_on(
    tmp_path: Path, answer: str
) -> None:
    fake = FakeAssessor(answers={"kept-1": answer})

    result = run(tmp_path, [kept(1), kept(2)], assessor=fake)

    first, second = verdict_lines(result)
    assert first["verdict"] == "error"
    assert first["score"] is None
    assert str(first["reasons"]).startswith("['model output did not fit the schema")
    assert second["verdict"] == "Yes"
    assert (result.assessed, result.errors) == (2, 1)


def test_csv_points_have_category_prefixes_and_jsonl_has_facts(tmp_path: Path) -> None:
    answer = {
        **json.loads(DEFAULT_ANSWER),
        "fit": ["Integration work.", "Python service."],
        "uncertain": ["Team size not stated."],
        "against": ["On-site support."],
        "facts": {
            "stack": "Python",
            "capacity": None,
            "clearance": None,
            "location": "On-site",
            "support": "Support included",
            "mobile": None,
        },
    }
    result = run(tmp_path, [kept(1)], assessor=FakeAssessor({"kept-1": json.dumps(answer)}))

    assert verdict_lines(result) == [{"id": "kept-1", **answer}]
    assert sample_rows(result)[0]["reasons"] == (
        "Fit: Integration work.\nFit: Python service.\n"
        "Uncertain: Team size not stated.\nAgainst: On-site support."
    )


def test_the_notice_cap_stops_the_run_and_says_so(tmp_path: Path) -> None:
    fake = FakeAssessor()

    result = run(
        tmp_path,
        [kept(1), dropped(1), kept(2), kept(3), dropped(2)],
        assessor=fake,
        caps=Caps(max_notices=2, max_cost_gbp=10.0),
    )

    assert fake.calls == ["kept-1", "kept-2"]
    assert [line["id"] for line in verdict_lines(result)] == ["kept-1", "dropped-1", "kept-2"]
    assert result.stopped_by == "max_notices"
    assert log_entries(result)[-1]["stopped_by"] == "max_notices"


def test_the_spend_cap_stops_the_run_before_the_next_call(tmp_path: Path) -> None:
    fake = FakeAssessor()

    result = run(
        tmp_path,
        [kept(n) for n in range(10)],
        assessor=fake,
        caps=Caps(max_notices=100, max_cost_gbp=2.5 * NOTICE_COST),
    )

    # Under the cap before the third call, over it after: at most one notice over.
    assert len(fake.calls) == 3
    assert result.stopped_by == "max_cost"
    assert result.cost_gbp == pytest.approx(3 * NOTICE_COST)
    assert len(verdict_lines(result)) == 3


def test_tokens_and_cost_are_summed(tmp_path: Path) -> None:
    result = run(tmp_path, [kept(1), kept(2), dropped(1)])

    assert (result.tokens_in, result.tokens_out) == (2000, 400)
    assert result.cost_gbp == pytest.approx(2 * NOTICE_COST)


def test_the_run_log_records_the_run_and_nothing_else(tmp_path: Path) -> None:
    result = run(tmp_path, [kept(1), dropped(1)], assessor=FakeAssessor(answers={"kept-1": "?"}))

    entries = log_entries(result)
    assert [entry["event"] for entry in entries] == ["start", "notice_error", "end"]
    for entry in entries:
        assert set(entry) <= RUN_LOG_KEYS
    start, _, end = entries
    assert start["run_id"] == "20261207T100000Z-abcd"
    assert start["command"] == "assess"
    assert start["commit"] == "abc1234"
    assert start["options"] == {"file": "notices.jsonl", "deployment": "test-deployment"}
    assert end == {
        "event": "end",
        "time": end["time"],
        "run_id": "20261207T100000Z-abcd",
        "read": 2,
        "kept": 1,
        "assessed": 1,
        "errors": 1,
        "tokens_in": 1000,
        "tokens_out": 200,
        "cost_gbp": pytest.approx(NOTICE_COST),
        "stopped_by": None,
    }


def test_run_ids_sort_by_time() -> None:
    earlier = new_run_id(datetime(2026, 12, 7, 9, 59, 59, tzinfo=UTC))
    later = new_run_id(datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC))

    assert earlier.startswith("20261207T095959Z-")
    assert earlier < later
