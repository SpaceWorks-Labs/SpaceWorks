"""The password door and best-effort device remembrance honor their contracts."""

from unittest.mock import Mock

import pytest
from django.test import RequestFactory
from rest_framework.exceptions import AuthenticationFailed

from apps.accounts import login_risk
from apps.accounts.login_context import resolve_login
from apps.accounts.models import User


@pytest.mark.django_db
def test_platform_email_stays_unavailable_while_an_inactive_person_owns_it(settings):
    origin = "https://platform.example.test"
    settings.PLATFORM_STAFF_ORIGINS = [origin]
    email = "shared-login@example.test"
    root = User.objects.create_superuser(username="login-root", email=email, password="root-password")
    User.objects.create_user(username="inactive-person", email=email, is_active=False)
    request = RequestFactory().post("/api/v1/auth/login", HTTP_ORIGIN=origin)

    with pytest.raises(AuthenticationFailed) as caught:
        resolve_login({"username": email, "password": "root-password"}, request)

    assert (caught.value.status_code, caught.value.get_codes()) == (401, "no_active_account")
    _, surface = resolve_login({"username": root.username, "password": "root-password"}, request)
    assert surface == "platform"


@pytest.mark.django_db
def test_login_success_survives_device_remembrance_audit_failure(monkeypatch):
    user = User.objects.create_user(username="remember-me")
    request = RequestFactory().post("/api/v1/auth/login")
    monkeypatch.setattr(login_risk.device_memory, "remember", Mock(return_value=(None, "test-token", True)))
    monkeypatch.setattr(login_risk.login_risk_networks, "remember", Mock(return_value=None))
    monkeypatch.setattr(login_risk.audit_events, "record_auth_event", Mock(side_effect=RuntimeError("audit offline")))

    assert login_risk.record_success(request, user, method="password", web=True) is None
