"""A module or capability switch holds no events admission, so it may not call an events strict entry.

The strict registry demands an admission when such a helper touches a private event row (500 on the switch).
Needs no database."""
import ast
from importlib import import_module
from pathlib import Path

from apps.encryption.events_admission import is_strict_entry
from apps.event_reimbursements import programme_workflow

BACKEND = Path(__file__).resolve().parents[2]
CLOCK = ("module_clock_changed", "_resume_claim_clock", "_resume_award_clock")


def _tree(path):
    return ast.parse(path.read_text(encoding="utf-8-sig"))


def _imported(node, package):
    """(name in the file, object) for one `from ... import` of this repository."""
    source = "." * node.level + (node.module or "")
    for alias in node.names:
        yield alias.asname or alias.name, getattr(import_module(source, package), alias.name, None)


def _strict(value):
    return callable(value) and not isinstance(value, type) and is_strict_entry(value)


def test_the_module_clock_calls_no_events_strict_entry():
    assert _strict(programme_workflow.changed)  # the control: the helper the clock once used is one
    tree = _tree(BACKEND / "apps/event_reimbursements/programme_workflow.py")
    found = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in CLOCK}
    assert set(found) == set(CLOCK)
    for name, function in found.items():
        names = dict(vars(programme_workflow))
        for node in ast.walk(function):
            if isinstance(node, ast.ImportFrom):
                names.update(_imported(node, "apps.event_reimbursements"))
        used = {node.id for node in ast.walk(function) if isinstance(node, ast.Name)}
        assert not {item for item in used if _strict(names.get(item))}, name


def test_no_space_switch_purge_or_archive_code_imports_an_events_strict_entry():
    """Everything under apps/makerspaces: install, uninstall, capability switches, archive and purge."""
    found = []
    for path in (BACKEND / "apps/makerspaces").rglob("*.py"):
        if "migrations" in path.parts:
            continue
        for node in ast.walk(_tree(path)):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("apps.events"):
                found += [(path.name, name) for name, value in _imported(node, "apps.makerspaces") if _strict(value)]
    assert not found, found
