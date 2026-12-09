"""Run cost reporting uses synthetic logs only."""

import json
from pathlib import Path

import pytest

from bids.cli import main


def write_log(root: Path, name: str, *entries: object) -> None:
    directory = root / "runs" / name
    directory.mkdir(parents=True)
    (directory / "run.log").write_text(
        "".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8"
    )


def start(command: str, time: str = "2026-12-07T10:00:00+00:00") -> dict[str, object]:
    return {"event": "start", "time": time, "command": command, "options": {"file": "SECRET"}}


@pytest.fixture
def runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    write_log(
        tmp_path,
        "fetch-1",
        start("fetch"),
        {"event": "call", "target": "SECRET"},
        {"event": "call"},
        {"event": "end", "calls": 2, "releases_read": 7, "written": 4, "cost_gbp": 0.2},
    )
    write_log(
        tmp_path,
        "assess-1",
        start("assess", "2026-12-06T23:30:00-02:00"),
        {
            "event": "end",
            "read": 4,
            "kept": 3,
            "assessed": 3,
            "tokens_in": 100,
            "tokens_out": 20,
            "cost_gbp": 1.25,
            "stopped_by": "max_cost",
        },
    )
    write_log(
        tmp_path,
        "eval-1",
        start("eval", "2026-12-01T10:00:00+00:00"),
        {"event": "end", "read": 8, "kept": 6, "assessed": 6, "cost_gbp": 2.0},
    )
    write_log(
        tmp_path,
        "eval-1/repeat-1",
        start("assess"),
        {"event": "end", "read": 4, "kept": 3, "assessed": 3, "cost_gbp": 1.0},
    )
    write_log(
        tmp_path,
        "unfinished",
        start("eval"),
        {"event": "failed", "error": "SECRET"},
    )
    write_log(
        tmp_path,
        "unfinished/repeat-1",
        start("assess"),
        {"event": "end", "read": 2, "kept": 1, "assessed": 1, "cost_gbp": 0.5},
    )
    return tmp_path


def json_report(capsys: pytest.CaptureFixture[str], *args: str) -> list[dict[str, object]]:
    assert main(["runs", "--json", *args]) == 0
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def test_json_rows_include_counts_costs_caps_and_nested_runs_once(
    runs: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = json_report(capsys)
    by_id = {row["run_id"]: row for row in rows if row["type"] == "run"}
    assert set(by_id) == {"fetch-1", "assess-1", "eval-1", "unfinished"}
    assert by_id["fetch-1"]["calls"] == 2
    assert (by_id["fetch-1"]["read"], by_id["fetch-1"]["kept"]) == (7, 4)
    assert by_id["assess-1"]["date"] == "2026-12-07"
    assert by_id["assess-1"]["stopped_by"] == "max_cost"
    assert by_id["assess-1"]["tokens_in"] == 100
    assert by_id["eval-1"]["cost_gbp"] == 2.0
    assert by_id["unfinished"]["status"] == "unfinished"
    assert by_id["unfinished"]["cost_gbp"] == 0.5
    command_totals = {row["command"]: row for row in rows if row["type"] == "command_total"}
    assert command_totals["eval"]["cost_gbp"] == 2.5
    weeks = {row["week"]: row for row in rows if row["type"] == "week_total"}
    assert weeks["2026-W50"]["cost_gbp"] == pytest.approx(1.95)
    assert weeks["2026-W50"]["model_cost_gbp"] == 1.75
    assert weeks["2026-W50"]["cost_per_week_gbp"] == 5.0
    assert "SECRET" not in json.dumps(rows)


def test_filters_apply_to_rows_and_totals(runs: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = json_report(capsys, "--since", "2026-12-07", "--command", "eval")
    assert [row["run_id"] for row in rows if row["type"] == "run"] == ["unfinished"]
    assert [row["cost_gbp"] for row in rows if row["type"] != "run"] == [0.5, 0.5]


def test_console_lists_runs_totals_and_no_private_text(
    runs: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["runs"]) == 0
    out = capsys.readouterr().out
    for text in ("fetch-1", "assess-1", "eval-1", "unfinished", "2026-W50", "5.00"):
        assert text in out
    assert "SECRET" not in out


def test_missing_runs_is_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["runs"]) == 0
    assert "no runs yet" in capsys.readouterr().out


def test_bad_lines_are_skipped_with_a_warning(
    runs: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with (runs / "runs" / "fetch-1" / "run.log").open("ab") as log:
        log.write(b"not json\n\xff\n[]\n")
    assert main(["runs", "--json"]) == 0
    output = capsys.readouterr()
    assert "3" in output.err
    assert "warning" in output.err.lower()
    assert (
        len(
            [
                json.loads(line)
                for line in output.out.splitlines()
                if json.loads(line)["type"] == "run"
            ]
        )
        == 4
    )


def test_unfinished_fetch_uses_logged_calls_and_cost_without_echoing_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_log(
        tmp_path,
        "fetch-2",
        start("fetch"),
        {"event": "call"},
        {"event": "failed", "calls": 1, "cost_gbp": 0.3, "error": "SECRET"},
    )
    rows = json_report(capsys)
    run = rows[0]
    assert (run["status"], run["calls"], run["cost_gbp"]) == ("unfinished", 1, 0.3)
    assert "SECRET" not in json.dumps(rows)


def test_bad_entry_does_not_partly_change_the_report(
    runs: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with (runs / "runs" / "assess-1" / "run.log").open("a", encoding="utf-8") as log:
        log.write('{"event":"end","read":999,"cost_gbp":"bad"}\n')
    assert main(["runs", "--json"]) == 0
    output = capsys.readouterr()
    rows = [json.loads(line) for line in output.out.splitlines()]
    assess = next(row for row in rows if row.get("run_id") == "assess-1")
    assert (assess["read"], assess["cost_gbp"]) == (4, 1.25)
    assert "1 unreadable" in output.err


def test_bad_since_date_is_refused(runs: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["runs", "--since", "not-a-date"]) == 1
    assert "bids runs:" in capsys.readouterr().err
