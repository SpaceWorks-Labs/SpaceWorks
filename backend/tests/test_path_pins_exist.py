"""Every list that pins a file (or a function in it) by name must name something that exists.

A guard that reads a list of paths goes blind when a file moves and the list does not: it keeps passing while
it checks nothing. This test fails instead. It needs no database. Add new lists of paths here.
"""
import ast
import glob
import re
from pathlib import Path, PurePosixPath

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


# The two helpers after the file layout move; before it, a file's name is its path.
try:
    from tests.layout_files import flat_path
except ImportError:
    flat_path = PurePosixPath
GLOBBERS = {"glob", "rglob", "_modules", "layout_glob", "layout_rglob"}
APPS = BACKEND / "apps"
EVENTS = APPS / "events"


def _strings(node):
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _tree(path):
    return ast.parse(path.read_text(encoding="utf-8-sig"))


def _assigned(tree, name):
    return [node.value for node in ast.walk(tree) if isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)]


def _patterns(path):
    tree = _tree(path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in GLOBBERS:
            yield from (value for arg in node.args for value in _strings(arg) if value.endswith(".py"))
    for value in _assigned(tree, "SERVICE_PATTERNS"):
        yield from _strings(value)


def test_every_file_pattern_in_runtime_code_finds_a_file():
    """A scan such as rglob("views*.py") that matches nothing reports no error and checks nothing."""
    found, empty = 0, []
    for source in APPS.rglob("*.py"):
        if source == APPS / "core" / "layout.py":  # the move's helper: it joins these patterns from parts
            continue
        root = EVENTS if EVENTS in source.parents else APPS
        for pattern in _patterns(source):
            found += 1
            if not any(flat_path(PurePosixPath(p.relative_to(root).as_posix())).match(pattern)
                       for p in root.rglob("*.py")):
                empty.append(f"{source.relative_to(APPS).as_posix()}: {pattern}")
    assert found > 5
    assert empty == []


def _is_module(parts):
    path = EVENTS.joinpath(*parts)
    return path.with_suffix(".py").is_file() or (path / "__init__.py").is_file()


def test_events_tables_of_module_names_name_real_modules():
    """The events fence looks a command up by its module's name: a name no module has is never looked up."""
    preflight = _tree(EVENTS / "services_preflight.py") if (EVENTS / "services_preflight.py").is_file() else _tree(
        EVENTS / "services" / "preflight.py")
    names = [key.value for value in _assigned(preflight, "PERMISSIONS") for key in value.keys]
    names += [name for value in _assigned(preflight, "LOCAL_GATES") for name in _strings(value)]
    for node in ast.walk(preflight):
        if isinstance(node, ast.Compare) and getattr(node.left, "id", "") == "module":
            names += [name for item in node.comparators for name in _strings(item)]
    for value in _assigned(_tree(EVENTS / "runtime_registry.py"), "factories"):
        names += [key.value for key in value.keys]
    assert len(names) > 20
    assert sorted({name for name in names if not _is_module(name.split("."))}) == []


def test_events_command_keys_name_real_modules():
    from apps.events.services_capabilities import COMMAND_CAPABILITIES

    unknown = [command for command in COMMAND_CAPABILITIES if "." in command
               and not any(_is_module(command.split(".")[:end]) for end in range(1, command.count(".") + 1))]
    assert unknown == []
