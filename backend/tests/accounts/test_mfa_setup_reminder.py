"""After a recovery on the server the console reminds until a second step is set up or the person says no (decision 2323)."""
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.accounts import mfa_policy, mfa_setup_reminder, platform_authority
from apps.accounts.serializers_locale import MfaReminderDismissSerializer


@pytest.mark.parametrize("superadmin,flag,enrolled,due", [
    (True, True, False, True), (True, True, True, False), (True, False, False, False), (False, True, False, False)])
def test_it_is_due_only_for_a_recovered_superadmin_without_a_second_step(monkeypatch, superadmin, flag, enrolled, due):
    monkeypatch.setattr(platform_authority, "is_platform_superadmin", lambda _u: superadmin)
    monkeypatch.setattr(mfa_policy, "credential", lambda _u: SimpleNamespace(setup_reminder=flag))
    monkeypatch.setattr(mfa_policy, "is_enrolled", lambda _u, _row=None: enrolled)
    assert mfa_setup_reminder.due(SimpleNamespace(pk=1)) is due


@pytest.mark.parametrize("body", [{"dismiss_mfa_reminder": False}, {"dismiss_mfa_reminder": True, "preferred_locale": "de"},
                                  {"dismiss_mfa_reminder": "maybe"}])
def test_hiding_it_takes_exactly_one_clear_choice(body):
    with pytest.raises(ValidationError):
        MfaReminderDismissSerializer(data=body).is_valid(raise_exception=True)


def test_the_clear_choice_is_accepted():
    assert MfaReminderDismissSerializer(data={"dismiss_mfa_reminder": True}).is_valid()


@pytest.mark.django_db
def test_it_starts_with_a_recovery_and_ends_by_choice_with_one_audit_row():
    from rest_framework.test import APIClient
    from apps.accounts.mfa_recovery import reset_superadmin_mfa
    from apps.accounts.models import User
    from apps.audit.models import AuditLog

    admin = User.objects.create_superuser(username="reminded", password="original")
    client = APIClient()
    client.force_authenticate(admin)
    assert client.get("/api/v1/auth/me").data["mfa_recovery_reminder"] is False
    reset_superadmin_mfa(admin)
    admin.refresh_from_db()
    client.force_authenticate(admin)
    assert client.get("/api/v1/auth/me").data["mfa_recovery_reminder"] is True
    for _ in range(2):
        response = client.patch("/api/v1/auth/me", {"dismiss_mfa_reminder": True}, format="json")
        assert response.status_code == 200 and response.data["mfa_recovery_reminder"] is False
    assert AuditLog.objects.filter(action="auth.mfa_reminder_dismissed", target_id=str(admin.pk)).count() == 1


@pytest.mark.django_db
def test_setting_up_the_authenticator_ends_it():
    import base64
    import time

    from apps.accounts.mfa_crypto import totp
    from apps.accounts.mfa_recovery import reset_superadmin_mfa
    from apps.accounts.models import User
    from apps.accounts.models_mfa import UserMFA
    from apps.accounts.services_mfa import enable

    admin = User.objects.create_superuser(username="enrols", password="original")
    reset_superadmin_mfa(admin)
    row, secret = UserMFA.objects.get(user=admin), base64.b32encode(b"0123456789abcdefghij").decode()
    assert enable(admin, row, secret, totp(secret, int(time.time()) // 30))
    assert UserMFA.objects.get(user=admin).setup_reminder is False
