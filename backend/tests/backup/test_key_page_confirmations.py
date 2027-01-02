"""Decision 2465: purge and "record rotation" on the keys page happen only with the typed confirmation."""
import pytest
from django.contrib.messages import get_messages
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.backup import archive_reencrypt, platform_key_rotation
from apps.backup.models import BackupArchive
from tests.r2_superadmin_local.helpers import space
from tests.r2_superadmin_local.rcp_control import super_client

pytestmark = pytest.mark.django_db
KEYS = "admin:backup_backupkeyfingerprint_keys"


def _errors(response):
    return [str(m) for m in get_messages(response.wsgi_request) if m.level_tag == "error"]


def _archive(**fields):
    return BackupArchive.objects.create(
        scope=BackupArchive.Scope.MAKERSPACE, status=BackupArchive.Status.AVAILABLE,
        object_key=f"backup-archives/{BackupArchive.objects.count()}.age", **fields)


@pytest.mark.parametrize("typed", [{}, {"confirm": "server"}, {"confirm": "yes"}])
def test_a_rotation_is_not_recorded_without_the_typed_kind(typed, monkeypatch):
    recorded = []
    monkeypatch.setattr(platform_key_rotation, "record_rotation", lambda *args: recorded.append(args))
    _root, client = super_client()
    response = client.post(reverse(KEYS), {"action": "rotate_platform", **typed})
    assert response.status_code == 302 and len(_errors(response)) == 1 and not recorded


def test_a_rotation_with_the_typed_kind_is_recorded(monkeypatch):
    recorded = []
    monkeypatch.setattr(platform_key_rotation, "record_rotation",
                        lambda actor, kind: recorded.append(kind) or {"retired": [], "stale_archives": 0})
    _root, client = super_client()
    response = client.post(reverse(KEYS), {"action": "rotate_platform", "confirm": "platform"})
    assert not _errors(response) and recorded == ["platform"]


@pytest.mark.parametrize("sent,others,purged", [
    ({}, 1, False), ({"confirm": "purge"}, 1, True),
    ({"confirm": "purge"}, 0, False), ({"confirm": "purge", "last_backup": "1"}, 0, True),
])
def test_a_purge_needs_the_word_and_the_last_backup_a_second_tick(sent, others, purged, monkeypatch):
    done = []
    monkeypatch.setattr(archive_reencrypt, "purge_archive", lambda row, actor: done.append(row.pk))
    lab = space("purge-lab")
    row = _archive(makerspace=lab)
    for _ in range(others):
        _archive(makerspace=lab)
    _root, client = super_client()
    response = client.post(reverse(KEYS), {"action": "purge", "archive_id": str(row.pk), **sent})
    assert response.status_code == 302 and bool(done) is purged and bool(_errors(response)) is not purged
    assert not AuditLog.objects.filter(action="backup.purged").exists()


def test_the_page_says_what_depends_on_the_key_and_asks_for_the_word():
    _root, client = super_client()
    page = client.get(reverse(KEYS)).content.decode()
    assert 'id="confirm-platform"' in page and 'id="confirm-server"' in page
    assert "cannot be undone" in page
