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


def test_a_claim_asks_for_a_second_copy_under_the_lock():
    calls = _calls("services_import_job", "claim_import_job")
    assert calls.index("lock_archive") < calls.index("refuse_second_copy") < calls.index("select_for_update")
    early = _calls("selfhost_move_import", "import_selfhost_move")
    assert early.index("refuse_second_copy") < early.index("copyfileobj")


def test_the_lock_needs_a_transaction(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(archive_abort, "connection", SimpleNamespace(in_atomic_block=False))
    with pytest.raises(RuntimeError):
        archive_abort.lock_archive("a" * 64)


def test_a_copy_that_could_be_opened_again_is_refused_with_the_way_on(monkeypatch):
    """The two questions in order: is another import running, and is there another space (also an archived one)."""
    from types import SimpleNamespace

    from apps.tenant_migration.protocol_errors import TransitionConflictError

    answers = iter([False, True])

    class Copies:
        def filter(self, *_args, **_kwargs):
            return self

        exclude = filter

        def exists(self):
            return next(answers)

    monkeypatch.setattr(archive_abort.TenantImportJob, "objects", Copies())
    with pytest.raises(TransitionConflictError, match="Archive it and delete it for good, then try again"):
        archive_abort.require_no_other_copy(SimpleNamespace(archive_digest="a" * 64, migration_id="m"))


def test_the_pairing_list_asks_whether_the_switch_over_receipt_was_used_here(monkeypatch):
    """Builds the real query; Django checks every field name and path in it (backend-B07-r4 F2)."""
    from types import SimpleNamespace

    from apps.tenant_migration import import_expiry
    from apps.tenant_migration.models_protocol import MigrationPairing
    from apps.tenant_migration.serializers import PairingSerializer

    monkeypatch.setattr(import_expiry.DeploymentSigningKey, "objects", SimpleNamespace(
        values_list=lambda *_args, **_kwargs: SimpleNamespace(first=lambda: "here")))
    query = import_expiry.with_abort_state(MigrationPairing.objects.all()).query
    sql = str(query)
    assert "tenant_migration_receiptconsumption" in sql and "activate_target" in sql
    assert set(query.annotations) <= set(PairingSerializer.Meta.fields)
    assert {"abort_signed", "activated_here", "target_here"} == set(query.annotations)
