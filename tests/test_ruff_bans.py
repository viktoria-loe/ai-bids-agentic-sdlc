"""Record 0006: ruff's banned-api rule (TID251) stops key credentials."""

import subprocess
import sys
from pathlib import Path

import pytest

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def _ruff(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--no-cache",
            "--config",
            str(PYPROJECT),
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "source",
    [
        "from azure.core.credentials import AzureKeyCredential\n",
        "from azure.core.credentials import AzureNamedKeyCredential\n",
        "import azure.core.credentials\n\nkey = azure.core.credentials.AzureKeyCredential('x')\n",
    ],
)
def test_ruff_flags_a_key_credential(tmp_path: Path, source: str) -> None:
    path = tmp_path / "client.py"
    path.write_text(source, encoding="utf-8")
    result = _ruff(path)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "TID251" in result.stdout
    assert "record 0006" in result.stdout


def test_ruff_allows_default_azure_credential(tmp_path: Path) -> None:
    path = tmp_path / "client.py"
    path.write_text(
        "from azure.identity import DefaultAzureCredential\n\n"
        "credential = DefaultAzureCredential()\n",
        encoding="utf-8",
    )
    result = _ruff(path)
    assert result.returncode == 0, result.stdout + result.stderr
