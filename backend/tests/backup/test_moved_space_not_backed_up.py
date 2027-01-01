"""Decision 2465: a moving or moved-out space is refused before anything is written; other closed spaces are not."""
import uuid

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.backup.models import BackupArchive
from apps.backup.services import create_archive
from apps.backup.space_backup_schedule import due_spaces
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.models_source_gate import SourceMigrationGate as Gate
from tests.r2_superadmin_local.helpers import space, superadmin

pytestmark = pytest.mark.django_db


def _gate(lab, state, purpose=Gate.Purpose.MIGRATION):
    Gate.objects.create(makerspace=lab, state=state, purpose=purpose, owner_id=uuid.uuid4(),
                        heartbeat_at=timezone.now(), lease_expires_at=timezone.now())


def _backup(lab, trigger=BackupArchive.Trigger.ON_DEMAND):
    return create_archive(superadmin("backup-root"), scope=BackupArchive.Scope.MAKERSPACE,
                          makerspace=lab, trigger=trigger)


@pytest.mark.parametrize("state", [Gate.State.DRAINING, Gate.State.QUIESCED, Gate.State.MIGRATED_OUT])
def test_a_space_that_is_leaving_writes_no_row_and_no_audit_and_is_not_scheduled(state):
    lab = space("leaving-lab")
    _gate(lab, state)
    with pytest.raises(ValidationError, match="not backed up here"):
        _backup(lab)
    assert not BackupArchive.objects.exists()
    assert not AuditLog.objects.filter(action="backup.archive_requested").exists()
    assert lab not in due_spaces()


@pytest.mark.parametrize("closed", ["suspended", "archived", "backup_pause"])
def test_a_paused_or_archived_space_is_still_backed_up(closed):
    lab = space("closed-lab")
    if closed == "suspended":
        Makerspace.objects.filter(pk=lab.pk).update(lifecycle_state="suspended")
    elif closed == "archived":
        Makerspace.objects.filter(pk=lab.pk).update(archived_at=timezone.now())
    else:
        _gate(lab, Gate.State.QUIESCED, Gate.Purpose.BACKUP)
    lab.refresh_from_db()
    assert _backup(lab).makerspace_id == lab.pk
