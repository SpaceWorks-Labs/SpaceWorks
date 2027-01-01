"""End to end: back up one space, drift, preview, confirm, apply (#110d, #111 Q5/Q15/Q16, #113).

Real age keys, the real archive builder and MinIO; the Celery steps are called directly.
"""

import shutil
import subprocess
from contextlib import contextmanager
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.backup import space_restore_runner as runner, space_restore_services as services, space_restore_staging
from apps.backup.lost_files import files_missing
from apps.backup.models import BackupArchive, MakerspaceRestoreOperation as Op
from apps.backup.services import create_archive, run_archive
from apps.hardware_requests.models import HardwareRequest
from apps.inventory.models import InventoryProduct
from apps.makerspaces.models import Station
from apps.makerspaces.models_stations import StationCredential
from apps.notifications.models import Notification
from apps.payments.models import Payment
from apps.tenant_migration import object_storage
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.accounts.account_factories import make_staff
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.backup.space_restore_helpers import charge, fingerprint, make_user, put_public, read_public, seed_space
from tests.backup.test_compound_archive_e3 import allow_projection_databases  # noqa: F401
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)


def _keypair(tmp_path, name):
    identity = tmp_path / f"{name}.key"
    subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True)
    recipient = subprocess.run(["age-keygen", "-y", str(identity)], check=True, capture_output=True,
                               text=True).stdout.strip()
    return identity, recipient


@pytest.fixture
def restore_keys(settings, tmp_path, monkeypatch):
    if not all(shutil.which(binary) for binary in ("age", "age-keygen")):
        pytest.skip("the space restore round trip needs age and age-keygen")
    _platform_identity, platform = _keypair(tmp_path, "platform")
    server_identity, server = _keypair(tmp_path, "server")
    settings.BACKUP_AGE_RECIPIENT = platform
    settings.TENANT_MIGRATION_AGE_RECIPIENT = server
    settings.TENANT_MIGRATION_AGE_IDENTITY_FILE = str(server_identity)
    settings.BACKUP_OPS_DIR = str(tmp_path / "ops")
    settings.BACKUP_PRESIGN_DRAIN_SECONDS = 0
    settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 0
    monkeypatch.setattr("apps.backup.tasks_space_restore._dispatch", lambda task, op: None)
    return settings


def _backup(space, actor=None):
    archive = run_archive(create_archive(actor, scope="makerspace", makerspace=space).pk)
    assert archive.status == "available", archive.failure_detail
    assert archive.manifest["server_restorable"] is True
    return archive


def _superadmin():
    from apps.accounts.models import User
    return User.objects.create_superuser("restore-root", email="root@restore.test", password="x" * 20)


def test_restore_round_trip_keeps_audit_money_and_notifies(restore_keys):
    with enabled_encryption():
        root = _superadmin()
        member = make_user("restore-member")
        space, request = seed_space("restore-flow", member)
        manager = make_staff(space, username="restore-manager", email="manager@restore.test")
        archive = _backup(space, root)
        audit_before = AuditLog.objects.filter(makerspace=space).count()
        HardwareRequest.objects.filter(pk=request.pk).update(status="rejected")
        later = HardwareRequest.objects.create(makerspace=space, requester=member,
                                               requester_username=member.username, requester_name="Later")
        flagged = charge(space, member, "After the restore point")

        op = services.request_restore(root, space, archive)
        assert runner.run_preview(op.pk).stage == "preview_ready"
        op.refresh_from_db()
        assert op.preview["blocked"] is False
        assert [row["pk"] for row in op.preview["money_after_restore_point"]] == [str(flagged.pk)]
        with pytest.raises(Exception):
            services.confirm_restore(root, op, "wrong-slug")
        services.confirm_restore(root, op, space.slug)
        done = runner.run_apply(op.pk)

        assert done.stage == "completed", (done.error_code, done.error_detail)
        assert HardwareRequest.objects.get(pk=request.pk).status != "rejected"
        assert not HardwareRequest.objects.filter(pk=later.pk).exists()
        assert Payment.objects.filter(pk=flagged.pk).exists()
        assert done.safety_archive.trigger == BackupArchive.Trigger.SAFETY
        assert done.safety_archive.status == "available"
        assert AuditLog.objects.filter(makerspace=space).count() > audit_before  # live history kept
        actions = set(AuditLog.objects.filter(makerspace=space, action__startswith="backup.space_restore")
                      .values_list("action", flat=True))
        assert {"backup.space_restore_requested", "backup.space_restore_preview_ready",
                "backup.space_restore_confirmed", "backup.space_restore_completed"} <= actions
        assert Notification.objects.filter(makerspace=space, event="backup.space_restore_completed").exists()
        assert SourceMigrationGate.objects.get(makerspace=space).state == "open"
        assert manager.pk  # the space's managers are the email audience


def test_live_drift_after_preview_refuses_and_changes_nothing(restore_keys):
    with enabled_encryption():
        root = _superadmin()
        member = make_user("drift-member")
        space, request = seed_space("restore-drift", member)
        archive = _backup(space, root)
        op = services.request_restore(root, space, archive)
        runner.run_preview(op.pk)
        services.confirm_restore(root, Op.objects.get(pk=op.pk), space.slug)
        late = HardwareRequest.objects.create(makerspace=space, requester=member,
                                              requester_username=member.username, requester_name="Drift")
        failed = runner.run_apply(op.pk)
        assert failed.stage == "failed" and failed.error_code == "live_drift"
        assert HardwareRequest.objects.filter(pk=late.pk).exists()
        assert AuditLog.objects.filter(makerspace=space, action="backup.space_restore_failed").exists()
        assert Notification.objects.filter(makerspace=space, event="backup.space_restore_failed").exists()


def test_cross_space_reference_to_a_removed_row_blocks_the_restore(restore_keys):
    from apps.events.models import Event, EventCollaborator
    with enabled_encryption():
        root = _superadmin()
        member = make_user("cross-member")
        space, _request = seed_space("restore-cross", member)
        other, _ = seed_space("restore-cross-other", member)
        archive = _backup(space, root)
        event = Event.objects.create(makerspace=space, title="After backup", created_by=member,
                                     starts_at=timezone.now() + timedelta(days=2),
                                     ends_at=timezone.now() + timedelta(days=2, hours=1))
        EventCollaborator.objects.create(event=event, makerspace=other)
        op = services.request_restore(root, space, archive)
        runner.run_preview(op.pk)
        op.refresh_from_db()
        assert op.preview["blocked"] is True
        assert any(row["reason"] == "other_space" for row in op.preview["blocking"])
        with pytest.raises(Exception):
            services.confirm_restore(root, op, space.slug)


def test_restore_api_is_superadmin_only_and_confirm_needs_reauth(restore_keys):
    from rest_framework.test import APIClient

    from tests.stage4.helpers import bearer_client
    # One key for the whole test: every entry of enabled_encryption() makes a new master key.
    with enabled_encryption():
        root = _superadmin()
        member = make_user("api-member")
        space, _request = seed_space("restore-api", member)
        manager = make_staff(space, username="restore-api-manager")
        archive = _backup(space, root)
        url = reverse("admin-makerspace-restores", args=[space.pk])
        staff = APIClient()
        force_recent_authenticate(staff, manager)
        assert staff.post(url, {"archive": str(archive.pk)}, format="json").status_code == 403
        admin = APIClient()
        force_recent_authenticate(admin, root)
        created = admin.post(url, {"archive": str(archive.pk)}, format="json")
        assert created.status_code == 202, created.data
        runner.run_preview(created.data["id"])
        preview = Op.objects.get(pk=created.data["id"])
        assert preview.stage == "preview_ready", preview.error_detail
        confirm = reverse("admin-space-restore-confirm", args=[created.data["id"]])
        stale = bearer_client(root).post(confirm, {"confirm_slug": space.slug}, format="json")
        assert stale.status_code == 403 and stale.data["code"] == "recent_reauth_required"
        assert admin.post(confirm, {"confirm_slug": "nope"}, format="json").status_code == 400
        abort = admin.post(reverse("admin-space-restore-abort", args=[created.data["id"]]))
        assert abort.status_code == 200 and abort.data["stage"] == "aborted"
        assert admin.get(reverse("admin-backup-schedule")).status_code == 200
        assert staff.get(reverse("admin-backup-schedule")).status_code == 403


def test_a_lost_photo_costs_only_that_photo_through_the_runner_and_later_backups(
    restore_keys, monkeypatch, allow_projection_databases,
):
    """Decisions 2456 and 2459, the whole way: backup, damage, drift, preview, tick, real runner and gate."""
    with enabled_encryption():
        root = _superadmin()
        member = make_user("lost-member")
        space, request = seed_space("restore-lost", member)  # a loan and the space's logo
        lost_key, kept_key = "spike/restore-lost/drill.png", "spike/restore-lost/saw.png"
        for name, key in (("Drill", lost_key), ("Saw", kept_key)):
            put_public(key, f"photo-of-{name}".encode())
            InventoryProduct.objects.create(makerspace=space, name=name, image_key=key)
        paid = charge(space, member, "Before the backup")
        station = Station.objects.create(makerspace=space, kind=Station.Kind.HANDOVER, name="Front desk")
        StationCredential.objects.create(station=station, pin_digest="digest", pin_ciphertext=b"sealed")
        archive = _backup(space, root)

        # The store loses one photo, the backup's copy of it is damaged, and the space changes.
        object_storage.delete_object("public_image", lost_key)
        _damage_when_opened(monkeypatch, lost_key)
        HardwareRequest.objects.filter(pk=request.pk).update(status="rejected")
        InventoryProduct.objects.filter(makerspace=space, name="Saw").update(name="Renamed")
        written = []
        for name in ("copy_from_staging", "delete_object"):
            original = getattr(object_storage, name)
            monkeypatch.setattr(object_storage, name,
                                lambda *args, _original=original: (written.append(args), _original(*args))[1])

        op = services.request_restore(root, space, archive)
        assert runner.run_preview(op.pk).stage == "preview_ready"
        op.refresh_from_db()
        assert op.preview["damaged_files"]["count"] == 1 and op.preview["blocked"] is False
        before = fingerprint(space.pk)
        with pytest.raises(ValidationError) as refused:
            services.confirm_restore(root, op, space.slug)
        assert refused.value.detail["code"] == "missing_files_not_accepted"
        assert Op.objects.get(pk=op.pk).stage == "preview_ready" and fingerprint(space.pk) == before
        assert not BackupArchive.objects.filter(trigger=BackupArchive.Trigger.SAFETY).exists()

        services.confirm_restore(root, op, space.slug, without_missing_files=True)
        done = runner.run_apply(op.pk)
        assert done.stage == "completed", (done.error_code, done.error_detail)
        assert HardwareRequest.objects.get(pk=request.pk).status != "rejected"
        assert InventoryProduct.objects.get(makerspace=space, image_key=kept_key).name == "Saw"
        assert InventoryProduct.objects.filter(makerspace=space, image_key=lost_key).exists()
        assert Payment.objects.filter(pk=paid.pk).exists()
        assert read_public(kept_key) == b"photo-of-Saw" and read_public(space.logo_key) == b"logo-of-restore-lost"
        assert not object_storage.object_exists("public_image", lost_key)
        assert not [args for args in written if kept_key in args or space.logo_key in args]
        assert (done.report["files_missing"], done.report["safety_backup_lacks"]) == (1, 1)
        assert done.report["station_credentials_revoked"] == 1
        assert not StationCredential.objects.get(station=station).is_enabled
        meta = AuditLog.objects.get(action="backup.space_restore_completed").meta
        assert (meta["files_missing"], meta["safety_backup_lacks"]) == (1, 1)
        assert SourceMigrationGate.objects.get(makerspace=space).state == "open"

        # The restored record still names the photo: later backups go on and say so.
        assert files_missing(_backup(space, root).manifest) == 1
        whole = run_archive(create_archive(root, scope=BackupArchive.Scope.DEPLOYMENT).pk)
        assert whole.status == "available", whole.failure_detail
        assert files_missing(whole.manifest) == 1


def _damage_when_opened(monkeypatch, key):
    """Every opening of the restore point finds its copy of ``key`` damaged."""
    opened = space_restore_staging.opened_space_archive

    @contextmanager
    def damaged(*args):
        with opened(*args) as archive:
            (item,) = [item for item in archive.objects() if item["key"] == key]
            archive.object_path(item).write_bytes(b"damaged")
            yield archive

    monkeypatch.setattr(space_restore_staging, "opened_space_archive", damaged)
