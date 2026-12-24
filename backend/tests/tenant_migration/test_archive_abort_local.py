"""Every way to go live and every way to sign asks the same check under the same lock, without a database."""
import ast
from pathlib import Path

import pytest

from apps.tenant_migration import archive_abort

APP = Path(archive_abort.__file__).parent
SIGN, LIVE = "require_no_other_copy", "refuse_aborted_archive"


def _calls(module, function):
    tree = ast.parse((APP / f"{module}.py").read_text(encoding="utf-8"))
    body = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == function)
    names = [(node.lineno, getattr(node.func, "id", getattr(node.func, "attr", ""))) for node in ast.walk(body)
             if isinstance(node, ast.Call)]
    return [name for _line, name in sorted(names)]


@pytest.mark.parametrize("module, function, check, before", [
    ("target_abort", "abort_unfinished_import", None, "select_for_update"),
    ("target_cutover", "_abort_target_transaction", SIGN, "transition_target"),
    ("target_cutover", "_activate_target_transaction", LIVE, "transition_target"),
    ("selfhost_move_import", "_activate_locked", LIVE, "transition_target"),
    ("services_import_job", "claim_import_job", LIVE, "select_for_update"),
])
def test_the_archive_is_locked_and_checked_before_the_state_changes(module, function, check, before):
    calls = _calls(module, function)
    assert calls.index("lock_archive") < calls.index(before)
    if check:
        assert calls.index("lock_archive") < calls.index(check) < calls.index(before)


@pytest.mark.parametrize("module, function", [
    ("selfhost_move_import", "import_selfhost_move"), ("import_retry", "retry_import")])
def test_the_command_refuses_before_it_does_any_work(module, function):
    calls = _calls(module, function)
    assert calls.index(LIVE) < calls.index("run_import_job")


def test_the_lock_needs_a_transaction(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(archive_abort, "connection", SimpleNamespace(in_atomic_block=False))
    with pytest.raises(RuntimeError):
        archive_abort.lock_archive("a" * 64)
