"""A space frozen for a move takes no restore or drill rows; a suspended space may still be restored."""

import uuid
from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.contrib import messages
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup import admin_space_backup, space_restore_services as services, tasks, tasks_space_restore, views_drills
from apps.backup.models import BackupArchive, MakerspaceRestoreOperation as Op
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from tests.stage4.helpers import bearer_client
from tests.tenant_migration.source_gate_helpers import close_gate, make_actor, make_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_backup]


@pytest.fixture
def rig(monkeypatch):
    """A space with a restore point; key files, archive contents and the worker are stubbed."""
    monkeypatch.setattr(services, "require_server_identity", Mock())
    monkeypatch.setattr(services, "require_restorable", Mock())
    monkeypatch.setattr(tasks_space_restore, "dispatch_preview", Mock())
    monkeypatch.setattr(tasks_space_restore, "dispatch_apply", Mock())
    space, actor = make_space("restore-gate"), make_actor("restore-gate")
    archive = BackupArchive.objects.create(scope="makerspace", makerspace=space, status="available",
                                           object_key=f"gate/{uuid.uuid4()}", completed_at=timezone.now(),
                                           expires_at=timezone.now() + timedelta(days=1))
    return space, actor, archive


def _rows(space):
    return (Op.objects.filter(makerspace=space).count(),
            AuditLog.objects.filter(makerspace=space, action__startswith="backup.").count())


def test_a_frozen_space_takes_no_restore_request(rig):
    space, actor, archive = rig
    close_gate(space, actor)
    with pytest.raises(SourceMigrationGateClosed):
        services.request_restore(actor, space, archive)
    assert _rows(space) == (0, 0)
    tasks_space_restore.dispatch_preview.assert_not_called()


def test_a_frozen_space_takes_no_restore_confirmation(rig):
    space, actor, archive = rig
    op = Op.objects.create(makerspace=space, archive=archive, requested_by=actor, stage="preview_ready")
    close_gate(space, actor)
    with pytest.raises(SourceMigrationGateClosed):
        services.confirm_restore(actor, op, space.slug)
    op.refresh_from_db()
    assert op.stage == "preview_ready" and op.confirmed_by is None
    assert _rows(space) == (1, 0)
    tasks_space_restore.dispatch_apply.assert_not_called()


def test_a_suspended_space_may_be_restored(rig):
    space, actor, archive = rig
    Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    op = services.request_restore(actor, space, archive)
    Op.objects.filter(pk=op.pk).update(stage="preview_ready")
    op.refresh_from_db()
    assert services.confirm_restore(actor, op, space.slug).stage == "applying"
    assert _rows(space) == (1, 2)


def test_the_control_page_explains_the_freeze_and_returns_to_the_page(rig, rf, monkeypatch):
    space, actor, archive = rig
    close_gate(space, actor)
    monkeypatch.setattr(admin_space_backup, "require_recent_reauth", Mock())
    url = reverse("admin:makerspaces_makerspace_backup", args=[space.pk])
    request = rf.post(url, {"action": "restore", "archive_id": str(archive.pk)})
    request.user = actor
    admin = admin_space_backup.MakerspaceBackupAdminMixin()
    admin.message_user = Mock()
    response = admin._backup_action(request, space)
    assert response.status_code == 302 and response.url == url
    _request, text, level = admin.message_user.call_args.args
    assert level == messages.ERROR and "Nothing was changed" in text
    assert _rows(space) == (0, 0)


def test_a_frozen_space_queues_no_drill(rig, monkeypatch):
    space, actor, archive = rig
    close_gate(space, actor)
    monkeypatch.setattr(views_drills, "drills_configured", lambda: True)
    monkeypatch.setattr(views_drills, "latest_restorable_archive", lambda _: archive)
    monkeypatch.setattr(views_drills, "resident_delivery", lambda: True)
    delay = Mock()
    monkeypatch.setattr(tasks.run_restore_drill_now_task, "delay", delay)
    response = bearer_client(actor, recent=True).post(
        reverse("admin-platform-restore-drills"), {"makerspace_id": space.pk}, format="json")
    assert response.status_code == 423
    delay.assert_not_called()
    assert _rows(space) == (0, 0)
