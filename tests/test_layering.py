"""Record 0002: the four packages under src/bids/ call one way.

The checker reads each module's imports with ast, so it needs no import of the
code under test and catches imports inside functions too.
"""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "bids"

PACKAGES = ("sources", "dataset", "assess", "evals")

# What each package may import from the others (record 0002). cli.py may
# import from every package; __main__.py may import cli only; any other
# top-level module may import none.
ALLOWED: dict[str, frozenset[str]] = {
    "sources": frozenset({"dataset"}),
    "dataset": frozenset(),
    "assess": frozenset({"dataset"}),
    "evals": frozenset({"dataset", "assess"}),
}


def _module_name(root: Path, path: Path) -> list[str]:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ["bids", *parts]


def _imported_bids_parts(module: list[str], path: Path, node: ast.AST) -> list[list[str]]:
    """The bids.* names one import statement brings in, as parts after 'bids'."""
    names: list[str] = []
    if isinstance(node, ast.Import):
        names = [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom):
        if node.level == 0:
            base = node.module or ""
        else:
            package = module if path.name == "__init__.py" else module[:-1]
            anchor = package[: len(package) - (node.level - 1)]
            base = ".".join([*anchor, *([node.module] if node.module else [])])
        # "from bids import sources" imports the package named in the alias.
        if base == "bids":
            names = [f"bids.{alias.name}" for alias in node.names]
        else:
            names = [base]
    return [name.split(".")[1:] for name in names if name.split(".")[0] == "bids" and "." in name]


def forbidden_imports(root: Path) -> list[str]:
    """Every import under root that record 0002 forbids, as 'file:line imports name'."""
    problems: list[str] = []
    for path in sorted(root.rglob("*.py")):
        module = _module_name(root, path)
        owner = module[1] if len(module) > 1 else "__init__"
        if owner == "cli":
            continue
        allowed = ALLOWED.get(owner, frozenset())
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            for target in _imported_bids_parts(module, path, node):
                other = target[0]
                if other == owner:
                    continue
                if owner == "__main__" and other == "cli":
                    continue  # `python -m bids` only calls cli.main
                if other == "cli" or (other in PACKAGES and other not in allowed):
                    where = path.relative_to(root).as_posix()
                    name = "bids." + ".".join(target)
                    problems.append(f"{where}:{getattr(node, 'lineno', 0)} imports {name}")
    return problems


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_the_four_packages_exist() -> None:
    for package in PACKAGES:
        assert (SRC / package / "__init__.py").is_file(), f"src/bids/{package}/ is not a package"


def test_src_bids_has_no_forbidden_import() -> None:
    assert forbidden_imports(SRC) == []


@pytest.mark.parametrize(
    ("relative", "text", "expected"),
    [
        (
            "assess/rules.py",
            "import bids.sources.fat\n",
            "assess/rules.py:1 imports bids.sources.fat",
        ),
        (
            "assess/rules.py",
            "from bids.sources import fat\n",
            "assess/rules.py:1 imports bids.sources",
        ),
        ("assess/rules.py", "from bids import sources\n", "assess/rules.py:1 imports bids.sources"),
        (
            "assess/rules.py",
            "from ..sources import fat\n",
            "assess/rules.py:1 imports bids.sources",
        ),
        (
            "assess/rules.py",
            "def f():\n    import bids.evals\n",
            "assess/rules.py:2 imports bids.evals",
        ),
        ("dataset/load.py", "from bids.assess import x\n", "dataset/load.py:1 imports bids.assess"),
        (
            "sources/fat.py",
            "from bids.evals import report\n",
            "sources/fat.py:1 imports bids.evals",
        ),
        (
            "evals/report.py",
            "from bids.sources import fat\n",
            "evals/report.py:1 imports bids.sources",
        ),
        ("evals/report.py", "from bids.cli import main\n", "evals/report.py:1 imports bids.cli"),
        ("__main__.py", "from bids.assess import run\n", "__main__.py:1 imports bids.assess"),
    ],
)
def test_a_forbidden_import_is_reported(
    tmp_path: Path, relative: str, text: str, expected: str
) -> None:
    _write(tmp_path, relative, text)
    assert forbidden_imports(tmp_path) == [expected]


@pytest.mark.parametrize(
    ("relative", "text"),
    [
        ("assess/rules.py", "from bids.dataset import record\n"),
        ("assess/rules.py", "from . import caps\n"),
        ("sources/fat.py", "from bids.dataset import record\n"),
        ("evals/report.py", "from bids.assess import Assessor\nfrom bids.dataset import record\n"),
        ("cli.py", "from bids import assess, dataset, evals, sources\n"),
        ("__main__.py", "from bids.cli import main\n"),
        ("assess/rules.py", "import json\nfrom pathlib import Path\n"),
    ],
)
def test_an_allowed_import_is_not_reported(tmp_path: Path, relative: str, text: str) -> None:
    _write(tmp_path, relative, text)
    assert forbidden_imports(tmp_path) == []
