"""Every list that pins a file (or a function in it) by name must name something that exists.

A guard that reads a list of paths goes blind when a file moves and the list does not: it keeps passing while
it checks nothing. This test fails instead. It needs no database. Add new lists of paths here.
"""
import ast
import glob
import re
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
TOKEN = re.compile(r"(?<![\w./*-])((?:backend/|frontend/)?(?:apps|tests|src|scripts|config)/[\w./*-]*\.(?:py|tsx?|mjs|sh))"
                   r"(?![\w-])(?:::([A-Za-z_]\w*))?")
TEXT_LISTS = ("scripts/ci/*.txt", "scripts/ci/*.sh", "scripts/ci/check_*.py", "scripts/ci/plan_tests.py",
              "scripts/ci/test_parts.py", ".github/workflows/*.yml", ".github/CODEOWNERS", "backend/pytest.ini",
              "frontend/*.config.*", "frontend/tsconfig*.json")


def _names(path):
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    return {node.name for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


def _bases(source):
    # Workflows and scripts also name paths from inside backend/ or frontend/ (their working directory).
    if source.startswith("frontend/"):
        return (ROOT / "frontend", ROOT)
    return (ROOT, BACKEND, ROOT / "frontend")


def test_authority_source_files_exist():
    from apps.tenant_migration.authority_guards import AUTHORIZATION_SOURCES

    assert AUTHORIZATION_SOURCES
    assert [str(path) for path in AUTHORIZATION_SOURCES if not Path(path).is_file()] == []


def test_write_admission_allowlist_names_real_writers():
    from tests.write_admission_tracker import PRODUCTION_ALLOWLIST

    missing = []
    for path, writer, *_ in PRODUCTION_ALLOWLIST:
        source = BACKEND / "apps" / path
        if not source.is_file() or writer.rsplit(".", 1)[-1] not in _names(source):
            missing.append(f"{path}::{writer}")
    assert sorted(set(missing)) == []


@pytest.mark.parametrize("pattern", TEXT_LISTS)
def test_paths_named_in_ci_and_config_files_exist(pattern):
    missing = []
    for name in glob.glob(pattern, root_dir=ROOT, recursive=True):
        name = name.replace("\\", "/")
        text = (ROOT / name).read_text(encoding="utf-8-sig")
        for line in text.splitlines():
            if line.lstrip().startswith(("#", "//")):
                continue
            for token, symbol in TOKEN.findall(line):
                found = [hit for base in _bases(name) for hit in glob.glob(str(base / token), recursive=True)]
                if not found or (symbol and token.endswith(".py") and symbol not in _names(Path(found[0]))):
                    missing.append(f"{name}: {token}{'::' + symbol if symbol else ''}")
    assert sorted(set(missing)) == []


def test_recorded_source_paths_exist():
    """JSON ledgers of the runtime code that name a source file as {"path": "app/file.py"}."""
    missing = []
    for ledger in (BACKEND / "apps").rglob("*.json"):
        for path in re.findall(r'"path"\s*:\s*"([\w./]+\.py)"', ledger.read_text(encoding="utf-8-sig")):
            if not (BACKEND / "apps" / path).is_file():
                missing.append(f"{ledger.relative_to(BACKEND).as_posix()}: {path}")
    assert sorted(set(missing)) == []
