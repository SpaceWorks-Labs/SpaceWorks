"""FLOW-PLATFORM: backup and restore API writes in every object state (decision 1123).

Archive status, restore stage and the deployment recovery mode decide what each route may do; each case here
asserts the allowed answer, the refused answer, and that a refusal writes no audit row and moves nothing.
"""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.backup.digests import SUPPORTED_ARCHIVE_FORMATS
from apps.backup.models import (BackupArchive, DeploymentRecoveryState, PlatformBackupSettings,
                                RestoreOperation)
from tests.r2_superadmin_local.helpers import api, space, superadmin

pytestmark = pytest.mark.django_db
ADMIN = "/api/v1/admin"
A = BackupArchive.Status
FORMAT = sorted(SUPPORTED_ARCHIVE_FORMATS)[0]


def _archive(status, *, scope=BackupArchive.Scope.DEPLOYMENT, expires=True, makerspace=None):
    return BackupArchive.objects.create(
        scope=scope, status=status, makerspace=makerspace, object_key=f"backup-archives/{scope}/{status}.tar.age",
        age_encrypted=True, manifest={"format": FORMAT},
        expires_at=timezone.now() + timedelta(days=1) if expires else timezone.now() - timedelta(minutes=1))


def _audited(action):
    return AuditLog.objects.filter(action=action).count()


@pytest.mark.parametrize("status", [s.value for s in A])
def test_a_download_url_is_issued_only_for_an_available_unexpired_archive(status):
    archive = _archive(status)
    response = api(superadmin()).post(f"{ADMIN}/backups/{archive.pk}/download-url")
    if status == A.AVAILABLE:
        assert response.status_code == 200 and _audited("backup.download_url_issued") == 1
    else:
        assert response.status_code == 400 and _audited("backup.download_url_issued") == 0
        archive.refresh_from_db()
        assert archive.download_token_digest == ""


def test_an_expired_archive_keeps_its_download_url_only_while_no_newer_one_replaces_it():
    """Decision 2202: the newest good archive stays downloadable whatever its expiry."""
    archive = _archive(A.AVAILABLE, expires=False)
    BackupArchive.objects.filter(pk=archive.pk).update(completed_at=timezone.now() - timedelta(days=2),
                                                   object_key="backup-archives/older")
    client = api(superadmin())
    assert client.post(f"{ADMIN}/backups/{archive.pk}/download-url").status_code == 200
    newer = _archive(A.AVAILABLE)
    BackupArchive.objects.filter(pk=newer.pk).update(completed_at=timezone.now())
    assert client.post(f"{ADMIN}/backups/{archive.pk}/download-url").status_code == 400
    assert _audited("backup.download_url_issued") == 1


def test_an_unknown_archive_is_a_404_for_a_download_url():
    assert api(superadmin()).post(f"{ADMIN}/backups/00000000-0000-0000-0000-000000000000/download-url"
                                  ).status_code == 404


def test_a_dispatch_failure_marks_the_requested_deployment_archive_failed_and_answers_503(monkeypatch):
    def broken(_id):
        raise RuntimeError("broker down")

    monkeypatch.setattr("apps.backup.views_archives.run_backup_archive_task.delay", broken)
    response = api(superadmin()).post(f"{ADMIN}/platform/backups", {}, format="json")
    assert response.status_code == 503
    archive = BackupArchive.objects.get()
    assert archive.status == A.FAILED


def test_a_space_backup_is_404_for_an_unknown_space_and_allowed_for_an_archived_one(monkeypatch):
    queued = []
    monkeypatch.setattr("apps.backup.views_archives.run_backup_archive_task.delay", queued.append)
    root = api(superadmin())
    assert root.post(f"{ADMIN}/makerspace/999999/backups", {}, format="json").status_code == 404
    assert not BackupArchive.objects.exists()
    archived = space("bk-archived-space", archived_at=timezone.now())
    assert root.post(f"{ADMIN}/makerspace/{archived.pk}/backups", {}, format="json").status_code == 202
    assert len(queued) == 1  # an archived space keeps being backed up: the evidence trail outlives the archive


@pytest.mark.parametrize("status", [s.value for s in A])
def test_a_deployment_restore_is_requested_only_from_an_available_archive(status):
    archive = _archive(status)
    kind = RestoreOperation.Kind.values[0]
    response = api(superadmin()).post(f"{ADMIN}/platform/restores", {"archive": str(archive.pk), "kind": kind},
                                      format="json")
    if status == A.AVAILABLE:
        assert response.status_code == 202 and RestoreOperation.objects.count() == 1
        assert _audited("backup.restore_requested") == 1
    else:
        assert response.status_code == 400 and not RestoreOperation.objects.exists()
        assert _audited("backup.restore_requested") == 0


def test_a_makerspace_archive_cannot_be_restored_as_a_deployment():
    lab = space("bk-scope")
    archive = _archive(A.AVAILABLE, scope=BackupArchive.Scope.MAKERSPACE, makerspace=lab)
    response = api(superadmin()).post(f"{ADMIN}/platform/restores",
                                      {"archive": str(archive.pk), "kind": RestoreOperation.Kind.values[0]},
                                      format="json")
    assert response.status_code == 400 and not RestoreOperation.objects.exists()


def test_a_second_restore_is_refused_while_one_is_active_and_allowed_after_it_ends():
    archive = _archive(A.AVAILABLE)
    kind = RestoreOperation.Kind.values[0]
    root = api(superadmin())
    body = {"archive": str(archive.pk), "kind": kind}
    assert root.post(f"{ADMIN}/platform/restores", body, format="json").status_code == 202
    assert root.post(f"{ADMIN}/platform/restores", body, format="json").status_code == 400
    assert RestoreOperation.objects.count() == 1
    RestoreOperation.objects.update(stage=RestoreOperation.Stage.ABORTED)
    assert root.post(f"{ADMIN}/platform/restores", body, format="json").status_code == 202


def test_no_restore_can_be_requested_while_recovery_is_already_active():
    archive = _archive(A.AVAILABLE)
    state = DeploymentRecoveryState.load()
    state.mode = DeploymentRecoveryState.Mode.QUIESCED
    state.save(update_fields=["mode"])
    response = api(superadmin()).post(f"{ADMIN}/platform/restores",
                                      {"archive": str(archive.pk), "kind": RestoreOperation.Kind.values[0]},
                                      format="json")
    # The global quiescence gate answers before the service: 503 deployment_quiesced, never accepted.
    assert (response.status_code, response.json()["code"]) == (503, "deployment_quiesced")
    assert not RestoreOperation.objects.exists()


def _operation(stage):
    return RestoreOperation.objects.create(archive=_archive(A.AVAILABLE), kind=RestoreOperation.Kind.values[0],
                                           stage=stage)


@pytest.mark.parametrize("stage", [s.value for s in RestoreOperation.Stage])
def test_a_restore_decision_is_taken_only_while_quiesced(stage):
    quiesced = stage == RestoreOperation.Stage.QUIESCED
    op = _operation(stage)
    if quiesced:
        op.decision_deadline_at = timezone.now() + timedelta(minutes=5)
        op.save(update_fields=["decision_deadline_at"])
        state = DeploymentRecoveryState.load()
        state.mode, state.active_restore = DeploymentRecoveryState.Mode.QUIESCED, op
        state.save(update_fields=["mode", "active_restore"])
    response = api(superadmin()).post(f"{ADMIN}/platform/restores/{op.pk}/decision", {"decision": "proceed"},
                                      format="json")
    op.refresh_from_db()
    if quiesced:
        assert response.status_code == 200 and op.decision == RestoreOperation.Decision.PROCEED
        assert _audited("backup.restore_decided") == 1
    else:
        assert response.status_code == 400 and op.stage == stage
        assert _audited("backup.restore_decided") == 0


def test_a_decision_after_the_window_aborts_the_restore_and_changes_nothing_destructive():
    op = _operation(RestoreOperation.Stage.QUIESCED)
    op.decision_deadline_at = timezone.now() - timedelta(seconds=1)
    op.save(update_fields=["decision_deadline_at"])
    state = DeploymentRecoveryState.load()
    state.mode, state.active_restore = DeploymentRecoveryState.Mode.QUIESCED, op
    state.save(update_fields=["mode", "active_restore"])
    response = api(superadmin()).post(f"{ADMIN}/platform/restores/{op.pk}/decision", {"decision": "proceed"},
                                      format="json")
    op.refresh_from_db()
    assert response.status_code == 200 and op.stage == RestoreOperation.Stage.ABORTED
    assert _audited("backup.restore_decision_expired") == 1 and _audited("backup.restore_decided") == 0
    assert DeploymentRecoveryState.load().mode == DeploymentRecoveryState.Mode.NORMAL


def test_an_unknown_decision_word_is_refused_before_anything_is_locked():
    op = _operation(RestoreOperation.Stage.QUIESCED)
    response = api(superadmin()).post(f"{ADMIN}/platform/restores/{op.pk}/decision", {"decision": "yolo"},
                                      format="json")
    assert response.status_code == 400 and _audited("backup.restore_decided") == 0


def test_backup_settings_change_is_audited_and_a_bad_value_changes_nothing():
    root = api(superadmin())
    row = PlatformBackupSettings.load()
    flipped = not row.automatic_backups_enabled
    ok = root.patch(f"{ADMIN}/platform/backup-settings", {"automatic_backups_enabled": flipped}, format="json")
    assert ok.status_code == 200 and _audited("backup.settings_updated") == 1
    row.refresh_from_db()
    assert row.automatic_backups_enabled is flipped
    bad = root.patch(f"{ADMIN}/platform/backup-settings", {"retention_days": "abc"}, format="json")
    assert bad.status_code == 400 and _audited("backup.settings_updated") == 1


def test_drill_settings_are_bounded_audited_and_need_a_recent_reauthentication():
    root = api(superadmin())
    url = f"{ADMIN}/platform/restore-drills/settings"
    assert root.patch(url, {"restore_drill_interval_days": 14}, format="json").status_code == 200
    assert PlatformBackupSettings.load().restore_drill_interval_days == 14 and _audited("backup.settings_updated") == 1
    assert root.patch(url, {"restore_drill_interval_days": 366}, format="json").status_code == 400
    assert PlatformBackupSettings.load().restore_drill_interval_days == 14
    stale = APIClient(HTTP_HOST="localhost")
    stale.force_authenticate(superadmin("drill-stale-root"))  # no recorded re-authentication
    refused = stale.patch(url, {"restore_drill_interval_days": 7}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (403, "permission_denied")  # stale re-auth: 403
    assert PlatformBackupSettings.load().restore_drill_interval_days == 14


def test_a_drill_needs_the_restore_identity_a_known_space_and_a_restorable_archive(settings, monkeypatch):
    root = api(superadmin())
    lab = space("bk-drill")
    url = f"{ADMIN}/platform/restore-drills"
    settings.TENANT_MIGRATION_AGE_IDENTITY_FILE, settings.TENANT_MIGRATION_AGE_RECIPIENT = "", ""
    assert root.post(url, {"makerspace_id": lab.pk}, format="json").status_code == 409  # not configured
    settings.TENANT_MIGRATION_AGE_IDENTITY_FILE, settings.TENANT_MIGRATION_AGE_RECIPIENT = "/x", "age1x"
    assert root.post(url, {"makerspace_id": 999999}, format="json").status_code == 404
    assert root.post(url, {"makerspace_id": lab.pk}, format="json").status_code == 409  # no archive to open
    queued = []
    monkeypatch.setattr("apps.backup.views_drills.latest_restorable_archive", lambda _pk: _archive(A.AVAILABLE))
    monkeypatch.setattr("apps.backup.tasks.run_restore_drill_now_task.delay", lambda *a: queued.append(a))
    assert root.post(url, {"makerspace_id": lab.pk}, format="json").status_code == 202
    assert len(queued) == 1 and _audited("backup.drill_requested") == 1
