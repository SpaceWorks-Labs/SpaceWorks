"""Round 36, shard 04 (decisions 627, 760, 1016, FIX-756): the three event-payout recovery tasks, credited ONLY through proven targets.

The targets are green: ``attachment_processing.process`` (shard 03 of this round), ``retention.expire_asset`` (``round11_r22b_03``), ``retention.purge_payees`` and ``cleanup.delete_one``
(``round11_r33c_14`` / ``_05``). Each task runs for real, in autocommit (``TRANSACTIONAL_CASES``), on the ``round11_r33c_14_census_D04._bundle`` New York world; its only reads of the clock are the
forwarded ``now`` / ``timezone.now()`` the targets compare against. The object store is a double: ``process`` and ``delete_one`` run for real with a storage double wrapped around them (the task imports
them at call time, so the wrappers are installed on their import names); ``expire_asset`` and ``purge_payees`` touch no storage.

* ``tasks.run_due_retention_task``    one subject: an ABANDONED upload (``created_at + 24 h <= now``, inclusive) is expired by ``asset_id=``; a settled obligation's payee is purged by ``obligation_id=`` once
  ``purge_due_at <= now`` (inclusive); both without passing a ``now`` (the task reads the clock); naming both or neither subject is refused; a closed recovery fence refuses the task before dispatch
* ``tasks.sweep_retention_task``      the page sweep passes ONE ``now`` to both targets: the same abandoned upload expires and the same payee purges, at the same instant
* ``tasks.recover_finance_work_task`` validates ``uploaded`` assets of spaces with Events + reimbursements (the upload that is still within its 24 h life is validated, the one past it is not) and retries
  due cleanup locators (``next_attempt_at <= now``, inclusive) through ``delete_one``
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r33c_14_census_D04 import _bundle
from tests.census.round11_r36_03_census_D04 import DAY, _png, _state, _storage, _uploaded
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def _normal():
    from apps.backup.models import DeploymentRecoveryState
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": DeploymentRecoveryState.Mode.NORMAL})


def _assert_recovery_blocked(invoke, **kwargs):
    import pytest

    from apps.backup.models import DeploymentRecoveryState
    from apps.payments.event_payouts.attachment_models import FinanceAttachment
    from apps.payments.event_payouts.cleanup_models import FinanceObjectCleanup, FinanceSweepCursor
    from apps.payments.event_payouts.payee_models import EventPayeeRevision
    from apps.tenant_migration.task_gate import DeploymentRecoveryTaskBlocked

    DeploymentRecoveryState.objects.filter(pk=1).update(mode=DeploymentRecoveryState.Mode.QUIESCED)
    models = FinanceAttachment, FinanceObjectCleanup, FinanceSweepCursor, EventPayeeRevision
    before = [list(model.objects.order_by("pk").values()) for model in models]
    with pytest.raises(DeploymentRecoveryTaskBlocked) as refusal:
        invoke(**kwargs)
    assert str(refusal.value) == "Deployment recovery mode blocks background work."
    assert [list(model.objects.order_by("pk").values()) for model in models] == before


def _settled(b, patch, anchor):
    """The payee of a fully paid obligation (shard 14's purge world); returns the revision and its purge due instant."""
    from apps.payments.event_payouts import payout_workflow
    from apps.payments.event_payouts.payee_models import EventPayeeRevision
    from tests.payments.event_payouts.conftest import request_for
    from tests.payments.event_payouts.test_ledger import ready_payee, record_data
    payee = ready_payee(b)
    freeze(patch, anchor)
    data = record_data(b.obligation, payee, 150000)
    payout_workflow.record(request=request_for(b.actor, data), obligation_id=b.obligation.pk, data=data)
    due = EventPayeeRevision.objects.get(pk=payee.pk).purge_due_at
    assert due is not None, "a settled obligation schedules the purge"
    return payee, due


def run_due(invoke, case, patch):
    from apps.payments.event_payouts.payee_models import EventPayeeRevision
    _normal()
    b = _bundle(patch, case)
    data = _png()
    end = case.bounds[1]
    for at, expired in ((end - EDGE, 0), (end, 1)):  # the abandoned upload (24 h life) expires at its end instant
        row = _uploaded(b, data, created_at=end - DAY)
        freeze(patch, at)
        assert invoke(asset_id=row.pk) == {"expired": expired, "payees_purged": 0, "retry": 0}, (case.name, at)
        assert _state(row).state == ("expired" if expired else "uploaded"), (case.name, at, _state(row).state)
    payee, due = _settled(b, patch, end)
    for at, purged in ((due - EDGE, 0), (due, 1)):
        freeze(patch, at)
        assert invoke(obligation_id=str(b.obligation.pk))["payees_purged"] == purged, (case.name, at)
        assert (EventPayeeRevision.objects.get(pk=payee.pk).state == "purged") is bool(purged), (case.name, at)
    for given in ({}, {"asset_id": 1, "obligation_id": str(b.obligation.pk)}):
        try:
            invoke(**given)
            raised = False
        except ValueError:
            raised = True
        assert raised, (case.name, given)
    _assert_recovery_blocked(invoke, asset_id=row.pk)


def sweep(invoke, case, patch):
    from apps.payments.event_payouts.payee_models import EventPayeeRevision
    _normal()
    b = _bundle(patch, case)
    data = _png()
    end = case.bounds[1]
    payee, due = _settled(b, patch, end)
    row = _uploaded(b, data, created_at=due - DAY)  # its 24 h life ends at the very instant the payee falls due
    for at, hit in ((due - EDGE, 0), (due, 1)):
        freeze(patch, at)
        counts = invoke(limit=100)
        assert (counts["expired"], counts["payees_purged"]) == (hit, hit), (case.name, at, counts)
        assert _state(row).state == ("expired" if hit else "uploaded"), (case.name, at, _state(row).state)
        assert (EventPayeeRevision.objects.get(pk=payee.pk).state == "purged") is bool(hit), (case.name, at)
    _assert_recovery_blocked(invoke)


def recover(invoke, case, patch):
    from apps.makerspaces.models import Makerspace
    from apps.payments.event_payouts import attachment_processing, attachment_workflow, cleanup, scan_policy
    from apps.payments.event_payouts.cleanup_models import FinanceObjectCleanup
    _normal()
    b = _bundle(patch, case)
    Makerspace.objects.filter(pk=b.space.pk).update(enabled_modules=["request_workflow", "staff_admin", "events", "event_reimbursements"])
    patch.setattr(scan_policy, "current", lambda: scan_policy.ScannerPolicy("none"))
    data = _png()
    real_process, real_delete = attachment_processing.process, cleanup.delete_one
    removed = []
    patch.setattr(attachment_workflow, "process", lambda asset_id: real_process(asset_id, storage=_storage(data)))
    patch.setattr(cleanup, "delete_one", lambda cleanup_id: real_delete(cleanup_id, storage=NS(delete=removed.append)))
    end = case.bounds[1]
    for at, validated in ((end - EDGE, 1), (end, 0)):  # the 24 h upload life ends at ``end``
        row = _uploaded(b, data, created_at=end - DAY)
        freeze(patch, at)
        counts = invoke()
        assert (counts["validated"], counts["retry"]) == (validated, 0), (case.name, at, counts)
        assert _state(row).state == ("ready" if validated else "uploaded"), (case.name, at, _state(row).state)
    for at, deleted in ((end - EDGE, 0), (end, 1)):  # a locator is due from its next_attempt_at
        locator = FinanceObjectCleanup.objects.create(source_makerspace_id=2147483000, asset_id=uuid4().int % 2_000_000_000 + 1, bucket="private-test",
                                                      staging_key="finance/gone/" + uuid4().hex, object_key="finance/gone/" + uuid4().hex, next_attempt_at=end)
        freeze(patch, at)
        del removed[:]
        counts = invoke()
        assert counts["deleted"] == deleted and len(removed) == 2 * deleted, (case.name, at, counts, removed)
        assert (FinanceObjectCleanup.objects.get(pk=locator.pk).deleted_at is not None) is bool(deleted), (case.name, at)
        FinanceObjectCleanup.objects.filter(pk=locator.pk).update(next_attempt_at=None)  # settled: the next probe sees only its own locator
    _assert_recovery_blocked(invoke)


_T = "payments.event_payouts.tasks"
_K = ((_T, "run_due_retention_task", run_due), (_T, "sweep_retention_task", sweep), (_T, "recover_finance_work_task", recover))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset(CASES)
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
