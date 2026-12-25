"""Shared fixtures for the S-B login-security tests (local only)."""

from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User

ORIGIN = "http://localhost:5173"
PASSWORD = "risk-pass-123!"


@pytest.fixture
def mail(monkeypatch, settings):
    """Email "works": codes and alerts are captured instead of sent."""
    settings.AUTH_COOKIE_SECURE = False
    settings.PASSWORD_BREACH_CHECK_ENABLED = False
    settings.PUBLIC_APP_BASE_URL = "https://app.example.test"
    cache.clear()
    sent = []
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: True)

    def dispatch(**kwargs):
        sent.append(kwargs)
        return SimpleNamespace(status="sent")

    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", dispatch)
    return sent


def person(username="risk-person", **fields):
    return User.objects.create_user(username=username, email=f"{username}@example.test", password=PASSWORD,
                                    email_verified_at=timezone.now(), **fields)


def login(client, user, **headers):
    return client.post("/api/v1/auth/login", {"username": user.username, "password": PASSWORD},
                       format="json", HTTP_ORIGIN=ORIGIN, **headers)


def sign_in(client, user, sent):
    """Sign in with the password, and with the mailed code when the account has an address to send it to.

    ``sent`` is what the ``mail`` fixture collects. Returns the answer that carries the session.
    """
    with TestCase.captureOnCommitCallbacks(execute=True):
        first = login(client, user)
    assert first.status_code == 200, first.data
    if not User.objects.values_list("email", flat=True).get(pk=user.pk):
        return first
    assert first.data["purpose"] == "risk", first.data
    with TestCase.captureOnCommitCallbacks(execute=True):
        done = client.post("/api/v1/auth/mfa/verify", {
            "challenge": first.data["challenge"], "code": code_from(sent), "factor": "email_code",
        }, format="json", HTTP_ORIGIN=ORIGIN)
    assert done.status_code == 200, done.data
    return done


def code_from(sent):
    mails = [item for item in sent if item.get("event") == "security_login_code"]
    assert mails, "no login code was mailed"
    body = mails[-1]["text_body"]
    return next(token for token in body.split() if token.isdigit() and len(token) == 6)
