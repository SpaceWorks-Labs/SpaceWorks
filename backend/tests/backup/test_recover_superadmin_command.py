"""`recover_superadmin`: the break glass after a restore (audit gap 10) and on a running server (decision 2289)."""
from tests.account_split.sweep_helpers import (
    create_test_user as _create_test_user,
)

import pytest
from io import StringIO
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.backup.models import DeploymentRecoveryState

pytestmark = pytest.mark.django_db


def _quarantine():
    DeploymentRecoveryState.objects.update_or_create(
        pk=1,
        defaults={
            "mode": DeploymentRecoveryState.Mode.QUARANTINED,
            "quarantine_reason": "test",
            "quarantined_at": timezone.now(),
        },
    )


def _enrol(user):
    from apps.accounts.models_mfa import UserMFA
    from apps.accounts.models_webauthn import WebAuthnCredential
    UserMFA.objects.update_or_create(user=user, defaults={"secret": "x", "enabled_at": timezone.now()})
    WebAuthnCredential.objects.create(user=user, credential_id=f"cred-{user.pk}", public_key=b"k", rp_id="old.example")


def test_refuses_outside_quarantine_and_leaves_the_password_untouched():
    """On a running server it asks first, and it never sets a password."""
    admin = User.objects.create_superuser(username="break-glass", password="original")
    with pytest.raises(CommandError, match="changepassword"):
        call_command("recover_superadmin", "break-glass", yes=True, password="chosen")
    admin.refresh_from_db()
    assert admin.check_password("original")


def test_a_running_server_gets_a_one_time_link(settings, monkeypatch):
    from rest_framework.test import APIClient
    from apps.accounts.models_mfa import UserMFA
    from apps.accounts.models_webauthn import WebAuthnCredential
    origin = "http://localhost:5173"
    settings.PUBLIC_APP_BASE_URL, settings.PLATFORM_STAFF_ORIGINS = origin, [origin]
    told = []
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", lambda **kw: told.append(kw["to_email"]))
    admin = User.objects.create_superuser(username="lost", email="lost@example.test", password="original")
    User.objects.create_superuser(username="other", email="other@example.test", password="original")
    _enrol(admin)
    before = admin.credential_generation
    output = StringIO()

    call_command("recover_superadmin", "lost", yes=True, stdout=output)

    admin.refresh_from_db()
    assert admin.check_password("original") and admin.credential_generation > before
    assert not UserMFA.objects.get(user=admin).enabled_at
    assert not WebAuthnCredential.objects.filter(user=admin).exists()
    assert sorted(told) == ["lost@example.test", "other@example.test"]
    entry = AuditLog.objects.get(action="auth.mfa_host_recovered")
    raw = output.getvalue().split("#signin=", 1)[1].split()[0]
    assert entry.meta["passkeys_removed"] == 1 and raw not in str(entry.meta)

    def spend():
        return APIClient().post("/api/v1/auth/security-alerts/sign-in", {"sign_in_token": raw}, format="json",
                                HTTP_ORIGIN=origin)
    first = spend()
    assert first.status_code == 200 and first.data["surface"] == "platform", first.data
    assert spend().status_code == 400


def test_the_link_runs_out_and_a_member_link_never_opens_a_superadmin(settings):
    from rest_framework.test import APIClient
    from apps.accounts import security_sign_in_link, superadmin_recovery
    from apps.accounts.models_mfa import MFAChallenge
    origin = "http://localhost:5173"
    settings.PUBLIC_APP_BASE_URL, settings.PLATFORM_STAFF_ORIGINS = origin, [origin]
    admin = User.objects.create_superuser(username="late", password="original")
    old = superadmin_recovery.recover(admin).split("#signin=", 1)[1]
    MFAChallenge.objects.filter(user=admin).update(expires_at=timezone.now())
    admin.refresh_from_db()
    for raw in (old, security_sign_in_link.create(admin)):
        refused = APIClient().post("/api/v1/auth/security-alerts/sign-in", {"sign_in_token": raw}, format="json",
                                   HTTP_ORIGIN=origin)
        assert refused.status_code == 400


def test_a_second_run_ends_the_first_link(settings):
    from rest_framework.test import APIClient
    from apps.accounts import superadmin_recovery
    origin = "http://localhost:5173"
    settings.PUBLIC_APP_BASE_URL, settings.PLATFORM_STAFF_ORIGINS = origin, [origin]
    admin = User.objects.create_superuser(username="twice", password="original")
    first, second = (superadmin_recovery.recover(admin).split("#signin=", 1)[1] for _ in range(2))
    codes = [APIClient().post("/api/v1/auth/security-alerts/sign-in", {"sign_in_token": raw}, format="json",
                              HTTP_ORIGIN=origin).status_code for raw in (first, second)]
    assert codes == [400, 200]


def test_a_running_server_refuses_staff_and_members():
    person = _create_test_user(username="plain-person", password="original")
    _enrol(person)
    with pytest.raises(CommandError, match="Only an active platform superadmin"):
        call_command("recover_superadmin", "plain-person", yes=True)
    from apps.accounts.models_webauthn import WebAuthnCredential
    assert WebAuthnCredential.objects.filter(user=person).exists()


def test_after_a_restore_every_factor_goes_so_the_password_is_enough():
    from apps.accounts import mfa_policy
    _quarantine()
    admin = User.objects.create_superuser(username="restored", password="original")
    _enrol(admin)
    call_command("recover_superadmin", "restored", stdout=StringIO())
    admin.refresh_from_db()
    assert not mfa_policy.is_enrolled(admin)


def test_refuses_a_non_superadmin():
    _quarantine()
    _create_test_user(username="plain-user", password="original")
    with pytest.raises(CommandError, match="already be a superadmin"):
        call_command("recover_superadmin", "plain-user")


def test_establishes_the_durable_recovery_principal_under_quarantine(capsys):
    _quarantine()
    admin = User.objects.create_superuser(username="break-glass-2", password="original")

    call_command("recover_superadmin", "break-glass-2")

    state = DeploymentRecoveryState.objects.get(pk=1)
    assert state.recovery_principal_id == admin.pk
    admin.refresh_from_db()
    assert not admin.check_password("original")
    assert "One-time displayed password" in capsys.readouterr().out
    assert AuditLog.objects.filter(action="backup.recovery_superadmin_established").exists()


def test_unknown_username_cannot_create_a_recovery_account():
    _quarantine()
    with pytest.raises(CommandError, match="not found"):
        call_command("recover_superadmin", "missing-account", stdout=StringIO())
    assert not User.objects.exists()
    assert DeploymentRecoveryState.objects.get(pk=1).recovery_principal_id is None
    assert not AuditLog.objects.filter(action="backup.recovery_superadmin_established").exists()


def test_explicit_password_recovers_a_disabled_admin_without_acknowledging_quarantine():
    _quarantine()
    admin = User.objects.create_superuser(username="disabled-admin", password="original")
    User.objects.filter(pk=admin.pk).update(
        is_active=False, is_staff=False, access_status=User.AccessStatus.SUSPENDED,
        must_change_password=True,
    )
    output = StringIO()
    password = "explicit-break-glass-password"

    call_command("recover_superadmin", admin.username, password=password, stdout=output)

    admin.refresh_from_db()
    state = DeploymentRecoveryState.objects.get(pk=1)
    assert admin.check_password(password)
    assert admin.is_active and admin.is_staff and not admin.must_change_password
    assert admin.access_status == User.AccessStatus.ACTIVE
    assert state.mode == DeploymentRecoveryState.Mode.QUARANTINED
    assert state.recovery_principal_id == admin.pk
    entry = AuditLog.objects.get(action="backup.recovery_superadmin_established")
    assert entry.actor_id == admin.pk
    assert password not in str(entry.meta)
    assert f"One-time displayed password: {password}" in output.getvalue()


def test_generated_password_is_the_password_actually_installed(monkeypatch):
    _quarantine()
    admin = User.objects.create_superuser(username="generated-admin", password="original")
    monkeypatch.setattr(
        "apps.backup.management.commands.recover_superadmin.secrets.token_urlsafe",
        lambda size: "generated-one-time-password",
    )
    output = StringIO()
    call_command("recover_superadmin", admin.username, stdout=output)
    admin.refresh_from_db()
    assert admin.check_password("generated-one-time-password")
    assert "One-time displayed password: generated-one-time-password" in output.getvalue()
