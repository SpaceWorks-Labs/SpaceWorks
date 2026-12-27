from tests.account_split.sweep_helpers import (
    configured_membership as _configured_membership,
    create_test_user as _create_test_user,
    make_role_account as _make_role_account,
    role_slug as _role_slug,
)
from datetime import timedelta
from urllib.parse import unquote, urlparse

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.models_reauthentication import ReauthenticationSession
from apps.audit.models import AuditLog
from apps.backup.models import ARCHIVE_PURGE_WARNING, BackupArchive
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from tests.accounts.reauth_helpers import force_recent_authenticate


pytestmark = pytest.mark.django_db


def authenticated(actor):
    # The archive and download-url writes require a recent re-authentication (decision 2054).
    client = APIClient()
    force_recent_authenticate(client, user=actor)
    return client


def manager_for(makerspace, username):
    actor = _make_role_account(
        makerspace,
        role_slug=_role_slug(MakerspaceMembership.Role.SPACE_MANAGER),
        username=username,
        access_status=User.AccessStatus.ACTIVE,
    )
    _configured_membership(user=actor, makerspace=makerspace)
    return actor


def test_makerspace_archives_are_superadmin_only(monkeypatch):
    """P1b (#111 Q2): a Space Manager no longer requests or lists archives."""
    own = Makerspace.objects.create(name="Own archive", slug="own-archive")
    manager = manager_for(own, "archive-manager")
    admin = User.objects.create_superuser(username="archive-tenant-super", password="secret")
    queued = []
    monkeypatch.setattr(
        "apps.backup.views_archives.run_backup_archive_task.delay", queued.append
    )
    url = reverse("admin-makerspace-backups", kwargs={"makerspace_id": own.pk})

    assert authenticated(manager).post(url, {}, format="json").status_code == 403
    assert authenticated(manager).get(url).status_code == 403
    response = authenticated(admin).post(url, {}, format="json")

    assert response.status_code == 202
    assert response.data["scope"] == BackupArchive.Scope.MAKERSPACE
    assert response.data["purge_warning"] == ARCHIVE_PURGE_WARNING
    assert queued == [response.data["id"]]
    assert AuditLog.objects.filter(action="backup.archive_requested").count() == 1


def test_deployment_archive_is_superadmin_only(monkeypatch):
    admin = User.objects.create_superuser(username="archive-super", password="secret")
    ordinary = _create_test_user(username="archive-ordinary")
    queued = []
    monkeypatch.setattr(
        "apps.backup.views_archives.run_backup_archive_task.delay", queued.append
    )
    url = reverse("admin-deployment-backups")

    assert authenticated(ordinary).post(url, {}, format="json").status_code == 403
    stale = authenticated(admin)  # a real session whose proof has run out
    ReauthenticationSession.objects.filter(user=admin).update(auth_time=timezone.now() - timedelta(minutes=11))
    refused = stale.post(url, {}, format="json")
    assert refused.status_code == 403
    assert refused.data["code"] == "recent_reauth_required"
    assert queued == []
    response = authenticated(admin).post(url, {}, format="json")
    assert response.status_code == 202
    assert response.data["scope"] == BackupArchive.Scope.DEPLOYMENT
    assert queued == [response.data["id"]]


def test_archive_download_token_is_bound_short_lived_and_single_use(monkeypatch):
    admin = User.objects.create_superuser(username="download-super", password="secret")
    archive = BackupArchive.objects.create(
        scope=BackupArchive.Scope.DEPLOYMENT,
        requested_by=admin,
        status=BackupArchive.Status.AVAILABLE,
        object_key="backup-archives/deployment/download.tar.age",
        age_encrypted=True,
        expires_at=timezone.now() + timedelta(days=1),
    )

    class Body:
        def iter_chunks(self):
            yield b"age-encrypted"

    monkeypatch.setattr("apps.backup.views_archives.storage.open_archive", lambda _key: Body())
    issue = authenticated(admin).post(
        reverse("admin-backup-download-url", kwargs={"archive_id": archive.pk})
    )
    token = unquote(urlparse(issue.data["url"]).path.rsplit("/", 1)[-1])
    path = reverse(
        "backup-archive-download",
        kwargs={"archive_id": archive.pk, "token": token},
    )

    assert issue.status_code == 200
    assert issue.data["purge_warning"] == ARCHIVE_PURGE_WARNING
    assert APIClient().get(path).status_code == 200
    assert APIClient().get(path).status_code == 404


def test_a_paused_space_backup_can_still_be_downloaded(monkeypatch):
    """Reviews G2-3 and G2-12: a paused space is backed up, so its file must be reachable over HTTP."""
    import hashlib
    import io

    from django.urls import reverse

    from apps.backup import services_access
    from apps.makerspaces.models import Makerspace

    class Body(io.BytesIO):
        def iter_chunks(self):
            yield self.getvalue()

    monkeypatch.setattr(services_access.storage, "open_archive", lambda _key: Body(b"sealed"))
    admin = User.objects.create_superuser(username="paused-download", password="secret")
    space = Makerspace.objects.create(name="Paused backup", slug="paused-backup")
    archive = BackupArchive.objects.create(
        scope=BackupArchive.Scope.MAKERSPACE, makerspace=space, requested_by=admin,
        status=BackupArchive.Status.AVAILABLE, object_key="backup-archives/makerspace/paused.tar.age",
        age_encrypted=True, expires_at=timezone.now() + timedelta(days=1),
        download_token_digest=hashlib.sha256(b"raw-token").hexdigest(),
        download_token_expires_at=timezone.now() + timedelta(minutes=5),
    )
    Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    response = APIClient().get(reverse("backup-archive-download", args=(archive.pk, "raw-token")))
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == b"sealed"
