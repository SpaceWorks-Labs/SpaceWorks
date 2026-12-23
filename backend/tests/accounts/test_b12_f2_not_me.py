"""B12 F2 (decision 2191): "This wasn't me" removes the ways in an intruder could have added."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import security_alerts
from apps.accounts.models import SecurityAlert, User, UserMFA, WebAuthnCredential
from apps.accounts.models_social import SocialIdentity
from apps.accounts.services_social_identity import _explicit_link
from apps.audit.models import AuditLog
from tests.accounts.login_risk_helpers import ORIGIN, mail, person  # noqa: F401
from tests.accounts.mfa_helpers import enrolled

pytestmark = pytest.mark.django_db
NOT_ME = "/api/v1/auth/security-alerts/not-me"


def _passkey(user, name, *, age):
    return WebAuthnCredential.objects.create(user=user, credential_id=f"b12-{name}", public_key=b"k",
                                             rp_id="localhost", created_at=timezone.now() - age)


def _use(user, mail, capture):
    with capture(execute=True):
        security_alerts.create(user, "new_device")
    item = [m for m in mail if m["event"] == "security_login_new_device"][-1]
    token = item["text_body"].split("#token=", 1)[1].split()[0]
    with capture(execute=True):
        used = APIClient().post(NOT_ME, {"token": token}, format="json", HTTP_ORIGIN=ORIGIN)
    assert used.status_code == 200, used.data
    return used.data


def test_phone_and_providers_go_and_older_factors_stay(mail, django_capture_on_commit_callbacks, monkeypatch):
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset", lambda *a, **k: None)
    user = person("b12-taken")
    User.objects.filter(pk=user.pk).update(phone_e164="+919800000001", phone_verified_at=timezone.now())
    SocialIdentity.objects.create(user=user, provider="google", provider_sub="intruder")
    row, _secret = enrolled(user, recovery_digests=["d1"])
    UserMFA.objects.filter(pk=row.pk).update(enabled_at=timezone.now() - timedelta(days=2))
    old = _passkey(user, "old", age=timedelta(days=2))

    data = _use(user, mail, django_capture_on_commit_callbacks)

    assert data["removed"] == {"phone": True, "providers": ["google"], "authenticator": False,
                               "passkeys": 0, "recovery_codes": False}
    user.refresh_from_db()
    assert user.phone_e164 == "" and user.phone_verified_at is None
    assert not SocialIdentity.objects.filter(user=user).exists()
    assert WebAuthnCredential.objects.filter(pk=old.pk).exists()
    row.refresh_from_db()
    assert row.enabled_at and row.recovery_digests == ["d1"]
    assert AuditLog.objects.filter(action="auth.social_identity_unlinked", actor=user).exists()


def test_factors_added_after_the_event_are_removed(mail, django_capture_on_commit_callbacks, monkeypatch):
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset", lambda *a, **k: None)
    user = person("b12-added")
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.create(user, "new_device")
    item = [m for m in mail if m["event"] == "security_login_new_device"][-1]
    token = item["text_body"].split("#token=", 1)[1].split()[0]
    SecurityAlert.objects.filter(user=user).update(sent_at=timezone.now() - timedelta(hours=1))
    row, _secret = enrolled(user, recovery_digests=["d1"])
    _passkey(user, "new", age=timedelta())

    data = APIClient().post(NOT_ME, {"token": token}, format="json", HTTP_ORIGIN=ORIGIN).data

    assert data["removed"]["authenticator"] and data["removed"]["passkeys"] == 1
    assert data["removed"]["recovery_codes"]
    row.refresh_from_db()
    assert row.enabled_at is None and row.secret == "" and row.recovery_digests == []
    assert not WebAuthnCredential.objects.filter(user=user).exists()


def test_linking_a_provider_raises_the_alert():
    user = person("b12-linked")
    _explicit_link(user, "google", "sub-b12")
    assert SecurityAlert.objects.filter(user=user, kind="mfa_changed").count() == 1
