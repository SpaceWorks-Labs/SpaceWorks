"""Round 16 shard 18 (decisions 760, 898): backup and certificate Celery tasks that carry real control flow around their (patched) services.

No instant is read by these task bodies; each is run for real with its collaborators replaced by recorders, so the verdict is what the task DID with them (the clock is frozen so a hidden clock read would show):

* ``tasks.scheduled_deployment_backup_task``  a completed run notifies every available archive and kicks the offsite push; no run means nothing is sent
* ``tasks.run_restore_drill_now_task``  a missing archive is a quiet no-op, a present one runs ONE drill and returns its outcome
* ``tasks_offsite.push_offsite_backups_task``  runs the four offsite steps in order and one failing step never fails the others
* ``certificates.tasks.render_one``  renders a stuck certificate and does nothing for a missing one
"""
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r16_05_census_D04 import _certificate
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import key


def deployment(invoke, case, patch):
    from apps.backup import tasks
    from apps.backup.models import BackupRun
    freeze(patch, case.now)
    notified, pushed = [], []
    archive = NS(pk=1)
    run = NS(status=BackupRun.Status.COMPLETE, archives=NS(filter=lambda **kwargs: [archive]))
    patch.setattr(tasks, "schedule_deployment_backup", lambda: run)
    patch.setattr("apps.backup.operator_notice.notify_archive_ready", lambda row: notified.append(row))
    patch.setattr(tasks, "dispatch_offsite_push", lambda: pushed.append(1))
    assert invoke() is True and notified == [archive] and pushed == [1], case.name
    run.status = BackupRun.Status.FAILED
    assert invoke() is False and pushed == [1, 1], case.name
    notified.clear()
    pushed.clear()
    patch.setattr(tasks, "schedule_deployment_backup", lambda: None)
    assert invoke() is False and notified == [] and pushed == [], case.name


def drill_now(invoke, case, patch):
    from apps.backup.models import BackupArchive
    freeze(patch, case.now)
    seen = []
    patch.setattr("apps.backup.restore_drill.run_drill", lambda row, actor=None: seen.append((row.pk, actor)) or NS(outcome="passed"))
    assert invoke(str(uuid4()), 0) is None and seen == [], case.name
    archive = fill(BackupArchive, {}, scope="deployment", status="available", expires_at=case.bounds[1])
    assert invoke(str(archive.pk), 0) == "passed" and seen == [(archive.pk, None)], case.name


def push(invoke, case, patch):
    freeze(patch, case.now)
    order = []

    def step(name, value):
        return lambda: order.append(name) or value

    def broken():
        order.append("pruned")
        raise RuntimeError("destination down")
    patch.setattr("apps.backup.offsite_push.enqueue_offsite_uploads", step("enqueued", 3))
    patch.setattr("apps.backup.offsite_push.push_due_uploads", step("pushed", 2))
    patch.setattr("apps.backup.offsite_retention.prune_offsite_copies", broken)
    patch.setattr("apps.backup.offsite_reverify.reverify_offsite_copies", step("reverified", 1))
    # One failing step never stops the others, and the run is then reported as failed.
    from apps.operations.sweep_isolation import SweepRunFailed
    with pytest.raises(SweepRunFailed):
        invoke()
    assert order == ["enqueued", "pushed", "pruned", "reverified"], case.name


def render_one(invoke, case, patch):
    freeze(patch, case.now)
    tenant = tenants(mk_world(case))[0]
    seen = []
    patch.setattr("apps.events.certificates.lifecycle.render_certificate", lambda row, **_more: seen.append(row.pk))
    row = _certificate(tenant, case.now)
    assert invoke(row.pk + 10_000_000) is None and seen == [], case.name
    invoke(row.pk)
    assert seen == [row.pk], case.name


_D, _N = key("backup.tasks", "scheduled_deployment_backup_task"), key("backup.tasks", "run_restore_drill_now_task")
_P, _R = key("backup.tasks_offsite", "push_offsite_backups_task"), key("events.certificates.tasks", "render_one")
CASES = {_D: callable_case(_D, deployment), _N: callable_case(_N, drill_now), _P: callable_case(_P, push), _R: callable_case(_R, render_one)}
DATABASE_CASES = set(CASES)
