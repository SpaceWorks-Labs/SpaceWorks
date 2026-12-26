"""Decision 2248: the console reminds the superadmins until one confirms the key files are copied."""
from types import SimpleNamespace

import pytest
from django.test import override_settings
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.backup import key_copies
from apps.backup.models import PlatformBackupSettings
from apps.backup.platform_key_rotation import fingerprint_of
from tests.backup.test_line_recovery_api import User, bearer_client

ONE = {"BACKUP_AGE_RECIPIENT": "platform-one", "TENANT_MIGRATION_AGE_RECIPIENT": "server-one",
       "SPACEWORKS_DEPLOYMENT_MODE": "host"}


def row(keys=None):
    return SimpleNamespace(key_copy_confirmed_keys=keys)


@override_settings(**ONE)
def test_the_reminder_stays_until_these_exact_keys_are_confirmed():
    both = {"platform": fingerprint_of("platform-one"), "server": fingerprint_of("server-one")}
    assert key_copies.key_copy_due(row())
    assert key_copies.key_copy_due(row({"platform": both["platform"]}))
    assert not key_copies.key_copy_due(row(both))
    with override_settings(TENANT_MIGRATION_AGE_RECIPIENT="server-two"):
        assert key_copies.key_copy_due(row(both))
    with override_settings(BACKUP_AGE_RECIPIENT="", TENANT_MIGRATION_AGE_RECIPIENT=""):
        assert not key_copies.key_copy_due(row()) and key_copies.key_copies() == []


@override_settings(**ONE)
def test_the_reminder_names_the_files_the_installer_made():
    assert key_copies.key_copies() == [
        {"kind": "platform", "file": "/var/lib/spaceworks/ops/work/age-identity.txt"},
        {"kind": "server", "file": "/var/lib/spaceworks/ops/restore-key/identity.txt"}]
    with override_settings(SPACEWORKS_DEPLOYMENT_MODE="managed"):
        assert [item["file"] for item in key_copies.key_copies()] == ["", ""]
    with override_settings(SPACEWORKS_OPS_HOST_DIR="/srv/spaceworks-ops"):
        assert [item["file"] for item in key_copies.key_copies()] == [
            "/srv/spaceworks-ops/work/age-identity.txt", "/srv/spaceworks-ops/restore-key/identity.txt"]


@pytest.mark.django_db
@pytest.mark.parametrize("mode", ["host", "managed"])
def test_a_superadmin_confirms_once_and_the_audit_log_says_who(mode, monkeypatch):
    # The request is not about the managed writer admission, which this test server cannot pass.
    monkeypatch.setattr("apps.operations.cloud_runtime.managed", lambda: False)
    actor = User.objects.create_superuser("key-copy", password="unused")
    url = reverse("admin-platform-backup-settings")
    with override_settings(**{**ONE, "SPACEWORKS_DEPLOYMENT_MODE": mode}):
        assert bearer_client(actor).get(url).data["key_copy_due"] is True
        assert bearer_client(actor).patch(url, {"confirm_key_copy": True}, format="json").status_code == 403
        client = bearer_client(actor, recent=True)
        assert client.patch(url, {"confirm_key_copy": False}, format="json").data["key_copy_due"] is True
        for _ in range(2):
            done = client.patch(url, {"confirm_key_copy": True}, format="json")
            assert done.status_code == 200 and done.data["key_copy_due"] is False
        assert done.data["key_copy_confirmed_at"] and "confirm_key_copy" not in done.data
    entry = AuditLog.objects.get(action="backup.key_copy_confirmed", actor=actor)
    assert entry.meta == {"keys": ["platform", "server"]}


@pytest.mark.django_db
def test_the_confirmation_cannot_be_hidden_inside_another_change():
    actor = User.objects.create_superuser("key-copy-mixed", password="unused")
    before = PlatformBackupSettings.load().retention_days
    with override_settings(**ONE):
        reply = bearer_client(actor, recent=True).patch(
            reverse("admin-platform-backup-settings"),
            {"confirm_key_copy": True, "retention_days": before + 1}, format="json")
    assert reply.status_code == 400
    saved = PlatformBackupSettings.load()
    assert saved.retention_days == before and saved.key_copy_confirmed_at is None
