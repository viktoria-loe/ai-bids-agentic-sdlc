"""Evaluation judge integration on synthetic notices."""

import json
from pathlib import Path

from bids.assess.config import Caps, Price, RuleFilterSettings
from bids.assess.fake import DEFAULT_ANSWER, FakeAssessor
from bids.dataset.record import TenderRecord
from bids.evals.judge import Judgement
from bids.evals.runner import run_eval


class FakeJudge:
    def __init__(self, *, malformed: bool = False) -> None:
        self.calls: list[str] = []
        self.malformed = malformed

    def judge(self, record: TenderRecord, output: object) -> Judgement:
        self.calls.append(record.id)
        if self.malformed:
            return Judgement(None, "judge output did not fit the schema", 1000, 0)
        return Judgement(
            output={
                "grounded": {"pass": True, "reason": "Supported."},
                "matches": (
                    {"pass": True, "reason": "Same point."} if record.label_reason else None
                ),
            },
            error=None,
            tokens_in=1000,
            tokens_out=0,
        )


def test_judges_first_repeat_even_without_labels(tmp_path: Path) -> None:
    records = [
        TenderRecord(id="a", source="fixture", title="AI", description="Synthetic text."),
        TenderRecord(
            id="b", source="fixture", title="AI", label="Yes", label_reason="Synthetic reason."
        ),
    ]
    judge = FakeJudge()
    run = run_eval(
        records,
        FakeAssessor(),
        set_path=tmp_path / "set.jsonl",
        repeats=3,
        caps=Caps(100, 10),
        rule_filter=RuleFilterSettings(cpv_prefixes=(), team_words=("AI",)),
        sample_turned_down=0,
        price=Price(1, 5),
        runs_dir=tmp_path,
        run_id="run",
        deployment="assessor",
        commit="synthetic",
        judge=judge,
        judge_price=Price(1, 0),
        judge_deployment="judge",
    )
    assert judge.calls == ["a", "b"]
    rows = [
        json.loads(line) for line in (run / "judge.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert rows[0]["grounded"]["pass"] is True
    assert rows[0]["matches"] is None
    assert rows[1]["matches"]["pass"] is True
    report = (run / "report.md").read_text(encoding="utf-8")
    assert "Grounded: 100.0% (2 notices; uncalibrated)" in report
    assert "Matches: 100.0% (1 notices; uncalibrated)" in report
    assert "## Code measures" in report


def test_judge_spend_stops_further_assessments_at_cap(tmp_path: Path) -> None:
    records = [TenderRecord(id=str(i), source="fixture", title="AI") for i in range(3)]
    assessor = FakeAssessor()
    judge = FakeJudge()
    run = run_eval(
        records,
        assessor,
        set_path=tmp_path / "set.jsonl",
        repeats=3,
        caps=Caps(100, 0.0025),
        rule_filter=RuleFilterSettings(cpv_prefixes=(), team_words=("AI",)),
        sample_turned_down=0,
        price=Price(1, 5),
        runs_dir=tmp_path,
        run_id="run",
        deployment="assessor",
        commit="synthetic",
        judge=judge,
        judge_price=Price(1, 0),
        judge_deployment="judge",
    )
    metadata = json.loads((run / "eval.json").read_text(encoding="utf-8"))
    assert assessor.calls == ["0"]
    assert judge.calls == ["0"]
    assert metadata["stopped_by"] == "max_cost"
    assert metadata["assessor_cost_gbp"] == 0.002
    assert metadata["judge_cost_gbp"] == 0.001
    assert metadata["cost_gbp"] == 0.003
    log = (run / "run.log").read_text(encoding="utf-8")
    assert '"judge_cost_gbp": 0.001' in log
    assert "Assessor cost: £0.0020; judge cost: £0.0010" in (run / "report.md").read_text(
        encoding="utf-8"
    )


def test_malformed_judge_answer_is_counted_and_not_scored(tmp_path: Path) -> None:
    record = TenderRecord(id="a", source="fixture", title="AI")
    run = run_eval(
        [record],
        FakeAssessor(),
        set_path=tmp_path / "set.jsonl",
        repeats=1,
        caps=Caps(100, 10),
        rule_filter=RuleFilterSettings(cpv_prefixes=(), team_words=("AI",)),
        sample_turned_down=0,
        price=Price(1, 5),
        runs_dir=tmp_path,
        run_id="run",
        deployment="assessor",
        commit="synthetic",
        judge=FakeJudge(malformed=True),
        judge_price=Price(1, 0),
        judge_deployment="judge",
    )
    metadata = json.loads((run / "eval.json").read_text(encoding="utf-8"))
    assert metadata["errors"] == 1
    report = (run / "report.md").read_text(encoding="utf-8")
    assert "Grounded: no notices (0 notices; uncalibrated)" in report
    assert "Matches: no notices (0 notices; uncalibrated)" in report


def test_disagreement_report_reads_points_and_preserves_error_and_filter_reasons(
    tmp_path: Path,
) -> None:
    answer = {
        **json.loads(DEFAULT_ANSWER),
        "fit": ["Python service."],
        "uncertain": ["Team size not stated."],
        "against": ["On-site support."],
    }
    records = [
        TenderRecord(id="a", source="fixture", title="AI", label="No"),
        TenderRecord(id="b", source="fixture", title="AI error", label="Yes"),
        TenderRecord(id="c", source="fixture", title="Roof works", label="Yes"),
    ]
    run = run_eval(
        records,
        FakeAssessor({"a": json.dumps(answer), "b": "not JSON"}),
        set_path=tmp_path / "set.jsonl",
        repeats=1,
        caps=Caps(100, 10),
        rule_filter=RuleFilterSettings(cpv_prefixes=(), team_words=("AI",)),
        sample_turned_down=0,
        price=Price(1, 5),
        runs_dir=tmp_path,
        run_id="run",
        deployment="assessor",
        commit="synthetic",
    )
    report = (run / "report.md").read_text()
    assert (
        "- Repeat 1: AI — label: No; verdict: Yes; reasons: "
        "Fit: Python service.; Uncertain: Team size not stated.; Against: On-site support."
    ) in report
    assert "verdict: error; reasons: model output did not fit the schema" in report
    assert "verdict: No; reasons: rule filter" in report
