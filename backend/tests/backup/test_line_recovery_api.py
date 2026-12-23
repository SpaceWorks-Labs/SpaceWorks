"""Recovery step-up and worker-dispatch regressions."""

import inspect
from unittest.mock import Mock
import uuid

import pytest
from django.contrib import messages
from django.urls import URLResolver, get_resolver, reverse

from apps.accounts.models import User
from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.audit.models import AuditLog
from apps.backup import admin_space_backup, tasks, views_drills
from apps.backup.models import DeploymentRecoveryState
from apps.backup.route_guard import validate_recovery_route_allowlists
from apps.backup.views_common import RecentRecoveryReauthentication
from tests.return_helpers import make_space
from tests.stage4.helpers import bearer_client


RECOVERY_WRITES = {
    "admin-deployment-backups", "admin-makerspace-backups", "admin-backup-download-url",
    "admin-restore-operations", "admin-restore-decision", "backup-recovery-state",
    "admin-space-restore-confirm", "admin-platform-backup-settings",
}
WRITE_METHODS = ("post", "put", "patch", "delete")
# Write routes that call require_recent_reauth inside each write method instead (also pinned by
# tests/accounts/test_sensitive_route_census_cx9_recon.py DIRECT_SITES); the source is checked below.
IN_METHOD_STEP_UP = {
    "admin-backup-destinations", "admin-backup-destination", "admin-backup-destination-push",
    "admin-backup-destination-retire", "admin-backup-destination-probe", "admin-backup-archive-rehydrate",
}
STEP_UP_EXEMPT = {
    "admin-makerspace-restores": "records a restore preview only; the destructive step is admin-space-restore-confirm",
    "admin-space-restore-abort": "abandons a previewed space restore; like a decision abort it must work without step-up",
}


def _leaves(patterns):
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            yield from _leaves(pattern.url_patterns)
        else:
            yield pattern


def _backup_write_routes():
    for route in _leaves(get_resolver().url_patterns):
        view = getattr(route.callback, "cls", None) or getattr(route.callback, "view_class", None)
        if view is None or not view.__module__.startswith("apps.backup"):
            continue
        writes = [method for method in WRITE_METHODS if callable(getattr(view, method, None))]
        if writes:
            yield route.name, view, writes


def _unguarded_backup_writes():
    missing = []
    for name, view, writes in _backup_write_routes():
        if RecentRecoveryReauthentication in getattr(view, "permission_classes", ()):
            continue
        if issubclass(view, RecentReauthenticationMixin) or name in STEP_UP_EXEMPT:
            continue
        if name in IN_METHOD_STEP_UP and all(
            "require_recent_reauth(request)" in inspect.getsource(getattr(view, method)) for method in writes
        ):
            continue
        missing.append(name)
    return missing


def test_registered_sensitive_recovery_routes_share_step_up_permission():
    checked = set()
    for route in _leaves(get_resolver().url_patterns):
        if route.name in RECOVERY_WRITES:
            checked.add(route.name)
            assert RecentRecoveryReauthentication in route.callback.cls.permission_classes
    assert checked == RECOVERY_WRITES
    validate_recovery_route_allowlists()


def test_every_backup_write_route_requires_a_step_up_or_a_named_exemption():
    names = {name for name, _view, _writes in _backup_write_routes()}
    assert RECOVERY_WRITES <= names
    assert set(STEP_UP_EXEMPT) | IN_METHOD_STEP_UP <= names, "stale exemption"
    assert _unguarded_backup_writes() == []


def test_backup_write_route_walk_fails_when_one_write_view_loses_its_step_up(monkeypatch):
    views = {name: view for name, view, _writes in _backup_write_routes() if name in RECOVERY_WRITES}
    for name, view in views.items():
        with monkeypatch.context() as patch:
            patch.setattr(view, "permission_classes", [
                permission for permission in view.permission_classes if permission is not RecentRecoveryReauthentication
            ])
            assert name in _unguarded_backup_writes()
    assert _unguarded_backup_writes() == []


@pytest.mark.django_db
def test_recovery_mutations_require_step_up_with_an_authenticated_platform_session():
    actor = User.objects.create_superuser("recovery-step-up", password="unused")
    client = bearer_client(actor)
    archive_id = uuid.uuid4()
    endpoints = [
        ("admin-deployment-backups", (), {}),
        ("admin-makerspace-backups", (1,), {}),
        ("admin-backup-download-url", (archive_id,), {}),
        ("admin-restore-operations", (), {"archive": str(archive_id), "kind": "rollback_in_place"}),
        ("admin-restore-decision", (archive_id,), {"decision": "proceed"}),
        ("admin-restore-decision", (archive_id,), {"decision": "reset"}),
        ("backup-recovery-state", (), {"acknowledgement": "test"}),
    ]
    for name, args, body in endpoints:
        response = client.post(reverse(name, args=args), body, format="json")
        assert response.status_code == 403, (name, response.data)
        assert response.data["code"] == "recent_reauth_required"


@pytest.mark.django_db
def test_backup_settings_change_needs_a_step_up_and_reading_does_not():
    # Decision 2159: shortening retention makes the pruner delete archives sooner.
    actor = User.objects.create_superuser("backup-settings-step-up", password="unused")
    url = reverse("admin-platform-backup-settings")
    stale = bearer_client(actor)
    assert stale.get(url).status_code == 200
    refused = stale.patch(url, {"retention_days": 1}, format="json")
    assert (refused.status_code, refused.data["code"]) == (403, "recent_reauth_required")
    assert not AuditLog.objects.filter(action="backup.settings_updated").exists()
    fresh = bearer_client(actor, recent=True)
    previous = fresh.get(url).data["retention_days"]
    requested = 10 if previous != 10 else 11
    response = fresh.patch(url, {"retention_days": requested}, format="json")
    assert (response.status_code, response.data["retention_days"]) == (200, requested)
    assert AuditLog.objects.filter(action="backup.settings_updated", actor=actor).count() == 1


@pytest.mark.django_db
def test_quiesced_step_up_route_is_available_to_the_platform_superadmin_only():
    root = bearer_client(User.objects.create_superuser("quiesced-root", password="unused"))
    member = bearer_client(User.objects.create_user("quiesced-member", password="unused"))
    state = DeploymentRecoveryState.load()
    state.mode = DeploymentRecoveryState.Mode.QUIESCED
    state.save(update_fields=("mode", "updated_at"))
    url = reverse("auth-reauth")
    response = member.get(url)
    assert response.status_code == 401
    assert response.data["code"] == "deployment_quiesced"
    assert root.get(url).status_code == 200


@pytest.mark.django_db
def test_space_backup_admin_rejects_a_malformed_archive_id(rf, monkeypatch):
    space = make_space("bad-archive-uuid")
    url = reverse("admin:makerspaces_makerspace_backup", args=[space.pk])
    request = rf.post(url, {"action": "restore", "archive_id": "not-a-uuid"})
    request.user = object()
    admin = admin_space_backup.MakerspaceBackupAdminMixin()
    admin.message_user = Mock()
    monkeypatch.setattr(admin_space_backup, "require_recent_reauth", Mock())

    response = admin._backup_action(request, space)

    assert response.status_code == 302
    assert response.url == url
    admin.message_user.assert_called_once_with(request, "That restore point does not exist.", messages.ERROR)


@pytest.mark.django_db
@pytest.mark.parametrize("has_broker", [True, False])
def test_drill_dispatch_refusal_has_no_success_audit(monkeypatch, has_broker):
    actor = User.objects.create_superuser("drill-dispatch", password="unused")
    space = make_space("drill-dispatch")
    monkeypatch.setattr(views_drills, "drills_configured", lambda: True)
    monkeypatch.setattr(views_drills, "latest_restorable_archive", lambda _: Mock(pk=uuid.uuid4()))
    monkeypatch.setattr(views_drills, "resident_delivery", lambda: has_broker)
    delay = Mock(side_effect=OSError("broker disconnected"))
    monkeypatch.setattr(tasks.run_restore_drill_now_task, "delay", delay)

    response = bearer_client(actor, recent=True).post(
        reverse("admin-platform-restore-drills"), {"makerspace_id": space.pk}, format="json",
    )

    assert response.status_code == 503
    assert response.data["code"] == "backup_worker_unavailable"
    assert delay.call_count == int(has_broker)
    assert not AuditLog.objects.filter(action="backup.drill_requested").exists()
