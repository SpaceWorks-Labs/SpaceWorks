"""A restore worker killed mid-way never leaves the space closed to writes (B16 F6)."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup.models import MakerspaceRestoreOperation as Op
from apps.backup.tasks_space_restore import resume_space_restores_task
from apps.tenant_migration.models import SourceMigrationGate as Gate
from apps.tenant_migration.source_gate import claim
from tests.tenant_migration.source_gate_helpers import close_gate, make_actor, make_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_backup]


def _killed_restore(label, *, lease_ended=True, applied=timedelta(hours=3)):
    """The gate closed exactly as `_apply_and_restore_objects` closes it, with no worker left."""
    space, actor = make_space(label), make_actor(label)
    op = Op.objects.create(makerspace=space, stage="applying", confirmed_by=actor, requested_by=actor,
                           applied_at=timezone.now() - applied)
    claim(space, actor, owner_id=op.pk)
    if lease_ended:
        Gate.objects.filter(makerspace=space).update(lease_expires_at=timezone.now() - timedelta(seconds=1))
    return space, op


def _state(space):
    return Gate.objects.get(makerspace=space).state


def test_the_sweep_reopens_the_space_and_fails_the_restore():
    space, op = _killed_restore("killed")
    resume_space_restores_task()
    op.refresh_from_db()
    assert _state(space) == Gate.State.OPEN
    assert (op.stage, op.error_code) == ("failed", "apply_interrupted")
    assert AuditLog.objects.filter(makerspace=space, action="tenant_migration.source_gate_recovered").count() == 1


def test_a_restore_already_marked_failed_still_gets_its_space_reopened():
    # The gate closes after the safety backup, so its lease can end after the operation was failed.
    space, op = _killed_restore("killed-later", lease_ended=False)
    resume_space_restores_task()
    op.refresh_from_db()
    assert op.stage == "failed" and _state(space) != Gate.State.OPEN
    Gate.objects.filter(makerspace=space).update(lease_expires_at=timezone.now() - timedelta(seconds=1))
    resume_space_restores_task()
    assert _state(space) == Gate.State.OPEN


def test_a_live_restore_and_another_migration_are_left_alone():
    running, _op = _killed_restore("running", lease_ended=False, applied=timedelta(minutes=1))
    moving = make_space("moving")
    close_gate(moving, make_actor("moving"), expired=True)  # a migration, not a restore
    resume_space_restores_task()
    assert _state(running) != Gate.State.OPEN and _state(moving) == Gate.State.QUIESCED
