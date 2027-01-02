"""Real WebAuthn completions share the alert seam; only mail transport is substituted."""
import pytest
from django.core.mail import get_connection
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.device_memory import remember
from apps.accounts.models import User, SecurityAlert
from apps.integrations.models import EmailLog
from apps.integrations.models_contract import NotificationDelivery
from tests.accounts.passkey_helpers import SoftAuthenticator
from tests.accounts.test_native_passkeys_0120 import deployment, stored, native_sign_in, BASE, RP_ID  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("native", [False, True])
def test_browser_and_native_passkey_new_device_alert_once(native, settings, monkeypatch, django_capture_on_commit_callbacks):
    settings.PII_ENCRYPTION_ENABLED = False
    settings.AUTH_COOKIE_SECURE = True
    settings.CORS_ALLOWED_ORIGINS = [BASE]
    connection = get_connection("django.core.mail.backends.locmem.EmailBackend")
    monkeypatch.setattr("apps.integrations.email.platform_mail_connection", lambda: (connection, "platform@example.test"))
    user = User.objects.create_user("alert-passkey", email="passkey@example.test", email_verified_at=timezone.now())
    remember(RequestFactory().get("/"), user)
    authenticator = SoftAuthenticator(origin=BASE, rp_id=RP_ID)
    stored(user, authenticator)
    client = APIClient()

    def browser(uv=True):
        options = client.post("/api/v1/auth/passkeys/authenticate/options", HTTP_ORIGIN=BASE)
        assert options.status_code == 200
        return client.post("/api/v1/auth/passkeys/authenticate/verify", {
            "ceremony": options.data["ceremony"], "credential": authenticator.assertion(options.data["options"], uv=uv)
        }, format="json", HTTP_ORIGIN=BASE)

    with django_capture_on_commit_callbacks(execute=True):
        response = native_sign_in(authenticator)[0] if native else browser()
    assert response.status_code == 200, response.data
    assert SecurityAlert.objects.filter(user=user, kind="new_device", delivery_state="sent").count() == 1
    assert list(EmailLog.objects.filter(source_kind="accounts.security_alert").values_list(
        "recipient_id", "to_email", "makerspace_id", "status")) == [(user.pk, user.email, None, "sent")]
    assert NotificationDelivery.objects.count() == 0
    if not native:
        assert response.cookies["sw_device"]["httponly"] is True
        assert response.cookies["sw_device"]["secure"] is True
        with django_capture_on_commit_callbacks(execute=True):
            again = browser()
        assert again.status_code == 200
        assert SecurityAlert.objects.filter(user=user).count() == 1
    else:
        from tests.accounts.test_social_first_grant import APP_ID, issue_challenge
        identity = {"platform": "apple", "app_id": APP_ID, "environment": "development"}
        challenge = issue_challenge(APIClient())
        options = APIClient().post("/api/v1/auth/device/passkey/options", {**identity, "challenge": challenge}, format="json")
        assert options.status_code == 200
        with django_capture_on_commit_callbacks(execute=True):
            again = APIClient().post("/api/v1/auth/device/passkey/login", {**identity, "challenge": challenge,
                "attestation": {"assertion": "opaque"}, "ceremony": options.data["ceremony"],
                "credential": authenticator.assertion(options.data["options"])}, format="json",
                HTTP_X_DEVICE_TRUST=response.data["device_trust"])
        assert again.status_code == 200
        assert SecurityAlert.objects.filter(user=user).count() == 1
    refused = browser(uv=False)
    assert refused.status_code == 400
    assert refused.data["code"] == "passkey_failed"
    assert SecurityAlert.objects.filter(user=user).count() == 1


def test_passkey_alert_rolls_back_with_session(monkeypatch):
    from django.db import transaction
    from apps.accounts import security_alerts
    user = User.objects.create_user("rollback-alert", email="rollback@example.test", email_verified_at=timezone.now())
    with pytest.raises(RuntimeError), transaction.atomic():
        security_alerts.new_device(user)
        raise RuntimeError("rollback")
    assert SecurityAlert.objects.filter(user=user).count() == 0
    assert EmailLog.objects.filter(recipient=user).count() == 0


def test_control_factor_completion_uses_the_alert_seam(settings, monkeypatch, django_capture_on_commit_callbacks):
    from django.test import Client
    from tests.accounts.control_mfa_helpers import force_control_mfa_login
    settings.PII_ENCRYPTION_ENABLED = False
    connection = get_connection("django.core.mail.backends.locmem.EmailBackend")
    monkeypatch.setattr("apps.integrations.email.platform_mail_connection", lambda: (connection, "platform@example.test"))
    user = User.objects.create_superuser("control-notice", "control@example.test", "Control password 112!",
        account_kind="platform", role="superadmin", email_verified_at=timezone.now())
    remember(RequestFactory().get("/"), user)
    client = Client()
    with django_capture_on_commit_callbacks(execute=True):
        force_control_mfa_login(client, user)
    assert SecurityAlert.objects.filter(user=user, kind="new_device", delivery_state="sent").count() == 1
    assert EmailLog.objects.filter(recipient=user, source_kind="accounts.security_alert", status="sent").count() == 1
    assert client.cookies["sw_device"]["httponly"] is True
