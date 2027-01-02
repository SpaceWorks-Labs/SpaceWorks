"""Rejected second factors never create sign-in alerts; verified completion does."""
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.device_memory import remember
from apps.accounts.mfa_crypto import totp
from apps.accounts.models import SecurityAlert
from django.test import RequestFactory
from tests.accounts.login_risk_helpers import login, mail, ORIGIN, person  # noqa: F401
from tests.accounts.mfa_helpers import enrolled

pytestmark = pytest.mark.django_db


def test_mfa_completion_new_device_once_and_wrong_factor_silent(mail, django_capture_on_commit_callbacks):
    user = person("mfa-notification-completion")
    remember(RequestFactory().get("/"), user)
    _, secret = enrolled(user)
    client = APIClient()
    first = login(client, user)
    assert first.status_code == 200
    assert first.data["mfa_required"] is True
    refused = client.post("/api/v1/auth/mfa/verify", {"challenge": first.data["challenge"], "code": "badcode"},
                          format="json", HTTP_ORIGIN=ORIGIN)
    assert (refused.status_code, refused.data["code"]) == (401, "authentication_failed")
    assert SecurityAlert.objects.filter(user=user, kind="new_device").count() == 0
    code = totp(secret, int(timezone.now().timestamp() // 30))
    with django_capture_on_commit_callbacks(execute=True):
        completed = client.post("/api/v1/auth/mfa/verify", {"challenge": first.data["challenge"], "code": code},
                                format="json", HTTP_ORIGIN=ORIGIN)
    assert completed.status_code == 200, completed.data
    assert SecurityAlert.objects.filter(user=user, kind="new_device", delivery_state="sent").count() == 1
    assert completed.cookies["sw_device"]["httponly"] is True


def test_control_refused_factor_and_familiar_device_do_not_create_signin_alerts(mail, django_capture_on_commit_callbacks):
    from django.test import Client
    from apps.accounts.models import User
    user = User.objects.create_superuser("control-familiar-notice", "control@example.test", "Control password 83!",
        account_kind="platform", role="superadmin", email_verified_at=timezone.now())
    _, secret = enrolled(user)
    _, trust, _ = remember(RequestFactory().get("/"), user)
    client = Client()
    client.cookies["sw_device"] = trust
    client.force_login(user)
    assert client.get("/mfa/control/").status_code == 200
    refused = client.post("/mfa/control/", {"code": "badcode"})
    assert refused.status_code == 200
    assert refused.context["error"] == "Verification failed. If this challenge expired, sign out and sign in again."
    assert SecurityAlert.objects.filter(user=user, kind="new_device").count() == 0
    with django_capture_on_commit_callbacks(execute=True):
        completed = client.post("/mfa/control/", {"code": totp(secret, int(timezone.now().timestamp() // 30))})
    assert (completed.status_code, completed.url) == (302, "/control/")
    assert SecurityAlert.objects.filter(user=user, kind="new_device").count() == 0
