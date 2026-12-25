"""PostgreSQL, two connections: the link of a security alert and an account ending in the same second.

Whoever holds the account waits until the other one is waiting for exactly this connection, so the locks really
meet. Neither may hang, neither may end with a database error, and the account is secured whichever was first.
"""

from datetime import timedelta
from threading import Event
from time import monotonic, sleep

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.test import APIClient

from apps.accounts import account_deletion, account_deletion_credentials, device_memory, security_alerts
from apps.accounts import staff_account_lifecycle as lifecycle
from apps.accounts.models import SecurityAlert, StaffInvitation, User
from apps.audit.models import AuditLog
from apps.makerspaces.secrets import encrypt_value
from tests.accounts.account_factories import grant_staff_role
from tests.accounts.login_risk_helpers import mail  # noqa: F401
from tests.accounts.test_account_deletion_races import connected
from tests.accounts.test_reauthentication import ORIGIN
from tests.accounts.test_support_m1d import account, m1d_config, proven  # noqa: F401
from tests.return_helpers import make_space
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor

pytestmark = pytest.mark.django_db(transaction=True)
NOT_ME = "/api/v1/auth/security-alerts/not-me"


def _until_somebody_waits_for_us():
    """Return once another session waits for a lock this connection holds. ``pg_locks`` is read live."""
    until = monotonic() + 4
    with connection.cursor() as cursor:
        while monotonic() < until:
            cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_locks WHERE NOT granted "
                           "AND pg_backend_pid() = ANY(pg_blocking_pids(pid)))")
            if cursor.fetchone()[0]:
                return
            sleep(0.02)
    raise AssertionError("the other side never waited for this one")


def _holding(monkeypatch, module, name, held):
    """Pause ``module.name``, called with the account locked, until the other side has run into that lock."""
    original = getattr(module, name)

    def paused(*args, **kwargs):
        if not held.is_set():
            held.set()
            _until_somebody_waits_for_us()
        return original(*args, **kwargs)

    monkeypatch.setattr(module, name, paused)


@pytest.fixture
def scene(mail, monkeypatch):  # noqa: F811
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset", lambda *a, **k: None)
    user, space = account(), make_space("not-me-race")
    grant_staff_role(user, space, role_slug="inventory_manager")
    security_alerts.create(user, "new_device")
    (alert,) = [m for m in mail if m["event"] == "security_login_new_device"]
    token = alert["text_body"].split("#token=", 1)[1].split()[0]
    invitation = StaffInvitation.objects.create(
        makerspace=space, role=space.roles.get(slug="inventory_manager"), created_by=user, token_digest="a" * 64,
        email_ciphertext=encrypt_value("new@example.test"), expires_at=timezone.now() + timedelta(days=2))
    return user, token, invitation


def _ending(kind, user):
    """The other side, ready to run: the proof and the administrator exist before the race starts."""
    if kind == "disabling":
        root = User.objects.create_superuser("not-me-race-root", password="Race root password 7!")

        def end():
            lifecycle.disable_account(root, user.pk, reason="Compromised account")
            return "ended"
        return end
    request = proven(user)

    def end():
        try:
            account_deletion.request_deletion(request)
            return "ended"
        except (AuthenticationFailed, PermissionDenied):
            return "signed out"
    return end


def _race(first, second, held):
    def after():
        assert held.wait(timeout=5)
        return second()

    with ThreadPoolExecutor(max_workers=2) as pool:
        one, two = pool.submit(connected, first), pool.submit(connected, after)
        return one.result(timeout=25), two.result(timeout=25)


def _use(token):
    return APIClient().post(NOT_ME, {"token": token}, format="json", HTTP_ORIGIN=ORIGIN)


def _secured(user, invitation):
    user.refresh_from_db()
    invitation.refresh_from_db()
    assert not user.has_usable_password() and invitation.revoked_at is not None
    assert not SecurityAlert.objects.filter(user=user, used_at__isnull=True).exists()
    assert AuditLog.objects.filter(action="auth.not_me_used", target_id=str(user.pk)).count() == 1


@pytest.mark.parametrize("kind", ["deletion", "disabling"])
def test_the_link_is_first(scene, monkeypatch, kind):
    user, token, invitation = scene
    end, held = _ending(kind, user), Event()
    _holding(monkeypatch, device_memory, "revoke_all", held)

    answer, ended = _race(lambda: _use(token), end, held)

    assert answer.status_code == 200 and answer.data["deletion_pending"] is False, answer.data
    _secured(user, invitation)
    # The session that asked for the deletion ended with the link; an administrator's decision still counts.
    assert ended == ("signed out" if kind == "deletion" else "ended")
    assert user.deletion_requested_at is None and user.is_active is (kind == "deletion")


@pytest.mark.parametrize("kind", ["deletion", "disabling"])
def test_the_end_of_the_account_is_first(scene, monkeypatch, kind):
    user, token, invitation = scene
    end, held = _ending(kind, user), Event()
    if kind == "deletion":
        _holding(monkeypatch, account_deletion_credentials, "revoke", held)
    else:
        _holding(monkeypatch, lifecycle, "_revoke_row", held)

    ended, answer = _race(end, lambda: _use(token), held)

    assert ended == "ended" and answer.status_code == 200, answer.data
    assert answer.data["deletion_pending"] is (kind == "deletion")
    _secured(user, invitation)
    assert user.is_active is False and (user.deletion_requested_at is not None) is (kind == "deletion")


def _sender(scene):
    """The same scene, but the account may send staff invitations; the request signed in before the race."""
    from apps.accounts import services_staff_invitations as invitations

    user, token, _old = scene
    space = make_space("not-me-race-sender")
    grant_staff_role(user, space, role_slug="space_manager")
    space.enabled_modules = sorted({*space.enabled_modules, "email"})
    space.enabled_features = sorted({*space.enabled_features, "staff.invitations"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    asked = User.objects.get(pk=user.pk)

    def send():
        try:
            invitations.issue(asked, space.pk, email="own-second-address@example.test", roles=["inventory_manager"])
            return "sent"
        except AuthenticationFailed:
            return "signed out"
    return user, token, space, send


def _none_open(user, space):
    assert not StaffInvitation.objects.filter(
        created_by=user, makerspace=space, accepted_at__isnull=True, revoked_at__isnull=True).exists()


def test_an_invitation_sent_while_the_link_holds_the_account(scene, monkeypatch):
    user, token, space, send = _sender(scene)
    held = Event()
    _holding(monkeypatch, device_memory, "revoke_all", held)

    answer, sent = _race(lambda: _use(token), send, held)

    assert answer.status_code == 200 and sent == "signed out", answer.data
    _none_open(user, space)


def test_the_link_used_while_an_invitation_is_being_sent(scene, monkeypatch):
    from apps.accounts import services_staff_invitations as invitations

    user, token, space, send = _sender(scene)
    held = Event()
    _holding(monkeypatch, invitations, "_create", held)

    sent, answer = _race(send, lambda: _use(token), held)

    assert sent == "sent" and answer.status_code == 200, answer.data
    _none_open(user, space)
