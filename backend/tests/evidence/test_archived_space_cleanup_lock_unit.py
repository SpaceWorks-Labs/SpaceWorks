"""An archived space still finishes a started photo expiry: every lock on that way admits it (no database)."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from apps.evidence import receipt_recovery
from apps.integrations import operation_failure_hooks, operation_failure_policy
from apps.makerspaces import limits_usage, storage_reservations
from apps.makerspaces.models import Makerspace
from apps.storage_capabilities import CapabilityError


@pytest.mark.parametrize("module,act", [
    (receipt_recovery, lambda: receipt_recovery.lock_space(7)),
    (limits_usage, lambda: limits_usage.free_storage(SimpleNamespace(pk=7), 5)),
    (storage_reservations, lambda: storage_reservations.release(SimpleNamespace(pk=7), "evidence/7/a")),
])
def test_the_lock_admits_an_archived_space(monkeypatch, module, act):
    asked = []
    monkeypatch.setattr(module, "lock_makerspace_rows",
                        lambda ids, **options: (asked.append((ids, options)), MagicMock())[1])
    monkeypatch.setattr(limits_usage, "release_storage_locked", lambda *_: None)
    monkeypatch.setattr(storage_reservations, "Reservation", MagicMock())
    if hasattr(module, "transaction"):
        monkeypatch.setattr(module, "transaction", SimpleNamespace(atomic=nullcontext))
    act()
    [(ids, options)] = asked
    assert ids == (7,) and options["role"] == "write" and options["archived_cleanup"] == (7,)


@pytest.mark.parametrize("archived_at", [None, "2026-12-01"])
def test_the_failure_alert_is_updated_for_an_archived_space(monkeypatch, archived_at):
    asked, rows = [], MagicMock()
    rows.filter.return_value.order_by.return_value.first.return_value = SimpleNamespace(
        pk=3, action="operations.failure_opened")
    policy = operation_failure_policy
    monkeypatch.setattr(policy, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(policy, "connection", MagicMock())
    monkeypatch.setattr(policy, "enter_pii_fence", lambda ids: None)
    monkeypatch.setattr(policy, "lock_makerspaces", lambda ids, **options: asked.append(("open", ids)))
    monkeypatch.setattr(policy, "lock_makerspace_rows",
                        lambda ids, **options: (asked.append(("archived", options["archived_cleanup"])), [])[1])
    monkeypatch.setattr(policy, "_rows", lambda space, key: rows)
    monkeypatch.setattr(policy, "observe", policy.observe.__wrapped__)
    written = []
    monkeypatch.setattr(policy.audit, "record", lambda actor, action, **_: written.append(action))
    operation_failure_hooks.evidence(MagicMock(), Makerspace(pk=7, archived_at=archived_at), recovered=True)
    assert asked == [("archived" if archived_at else "open", (7,))]
    assert written == ["operations.failure_recovered"]


def _recovery(monkeypatch, failure):
    from apps.operations.cloud_jobs import rotation
    from apps.tenant_migration import gate_runtime
    seen = []

    @contextmanager
    def admitted(pk, **_):
        yield True

    def settle(space, **_):
        seen.append(space.pk)
        if space.pk == 1:
            raise failure
        return 1, 1

    state, spaces = MagicMock(), MagicMock()
    spaces.objects.filter.return_value.in_bulk.return_value = {pk: SimpleNamespace(pk=pk) for pk in (1, 2)}
    for module, name, value in (
        (receipt_recovery, "DeploymentRecoveryState", state), (receipt_recovery, "Makerspace", spaces),
        (receipt_recovery, "_stuck", MagicMock()), (receipt_recovery, "_settle_space", settle),
        (rotation, "take", lambda *_: [1, 2]), (gate_runtime, "fanout_tenant_write", admitted),
    ):
        monkeypatch.setattr(module, name, value)
    return seen


def test_a_failing_space_never_stops_the_next_one(monkeypatch):
    seen = _recovery(monkeypatch, RuntimeError("no lock"))
    assert receipt_recovery.recover_interrupted_expiries(now=None) == 1
    assert seen == [1, 2]


def test_a_fenced_storage_attempt_still_ends_the_run(monkeypatch):
    seen = _recovery(monkeypatch, CapabilityError("storage_attempt_fenced"))
    with pytest.raises(CapabilityError):
        receipt_recovery.recover_interrupted_expiries(now=None)
    assert seen == [1]
