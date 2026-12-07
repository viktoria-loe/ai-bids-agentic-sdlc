"""`python -m bids` runs the same command as the `bids` console script (#58)."""

import subprocess
import sys
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "notices.jsonl"


def test_python_m_bids_prints_the_commands_and_exits_0() -> None:
    result = subprocess.run(  # noqa: S603 - fixed arguments, this interpreter
        [sys.executable, "-m", "bids", "--help"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert "assess" in result.stdout


def test_python_m_bids_exits_with_the_code_main_returns(tmp_path: Path) -> None:
    # No team profile: `main` returns 1 before any model call (#30).
    result = subprocess.run(  # noqa: S603 - fixed arguments, this interpreter
        [
            sys.executable,
            "-m",
            "bids",
            "assess",
            str(FIXTURE),
            "--profile",
            str(tmp_path / "no-profile.md"),
            "--runs-dir",
            str(tmp_path / "runs"),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert result.returncode == 1
    assert "no team profile" in result.stderr
