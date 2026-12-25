"""aud-security r4: only a real outage of Cloudflare lets a sign-in through; a refusal of our key is told (no database)."""

import json
import logging
from contextlib import nullcontext
from types import SimpleNamespace

import httpx
import pytest
from django.core.cache import cache
from django.test import RequestFactory

from apps.accounts import ip_guard_middleware, login_methods_status, turnstile
from apps.operations import operator_alerts

HOSTS = frozenset({"app.example"})
GOOD = {"success": True, "action": "login", "hostname": "app.example"}


@pytest.fixture(autouse=True)
def deployment(settings, monkeypatch):
    settings.TURNSTILE_SITE_KEY, settings.TURNSTILE_SECRET_KEY = "site-key", "secret-key"
    settings.TURNSTILE_HOSTNAMES, settings.TURNSTILE_FAIL_MODE = [], "open"
    monkeypatch.setattr(ip_guard_middleware, "_audit_captcha_failure", lambda source: None)
    cache.clear()
    yield
    cache.clear()


def _cloudflare(monkeypatch, status, body=None, text=None):
    def handler(request):
        if status is None:
            raise httpx.ConnectTimeout("slow", request=request)
        return httpx.Response(status, text=text) if text is not None else httpx.Response(status, json=body)

    monkeypatch.setattr(turnstile, "_transport", lambda: httpx.MockTransport(handler))


def _door():
    """None when the sign-in goes on to the password check, else the code of the refusal."""
    request = RequestFactory().post("/", HTTP_X_TURNSTILE_TOKEN="tok")
    answer = ip_guard_middleware._captcha(request, SimpleNamespace(address=None, key="k"), "login", HOSTS)
    return None if answer is None else json.loads(answer.content)["code"]


@pytest.mark.parametrize("status", [None, 500, 502, 503])
def test_a_real_outage_follows_the_fail_mode_and_is_not_our_fault(monkeypatch, settings, status):
    _cloudflare(monkeypatch, status, text="<html>")
    assert _door() is None
    settings.TURNSTILE_FAIL_MODE = "closed"
    assert _door() == "captcha_failed"
    assert not turnstile.refused_by_cloudflare()


@pytest.mark.parametrize("status, body, told", [
    (400, {"success": False, "error-codes": ["bad-request"]}, True),
    (400, None, True), (401, {}, True), (403, "blocked", True), (404, {}, True),
    (302, {}, True),
    (200, {"success": False, "error-codes": ["invalid-input-secret"]}, True),
    (429, {}, False),  # a flood of tokens must not switch the CAPTCHA off, and there is nothing to repair
    (400, {"success": False, "error-codes": ["invalid-input-response"]}, False),
    (400, {**GOOD}, True),
    (200, {"success": False, "error-codes": ["timeout-or-duplicate"]}, False),
    (200, {"success": False}, False),
])
def test_any_other_answer_refuses_and_a_fault_of_ours_is_told(monkeypatch, status, body, told):
    _cloudflare(monkeypatch, status, body)
    assert _door() == "captcha_failed"
    assert turnstile.refused_by_cloudflare() is told


def test_an_unreadable_page_with_status_200_is_no_outage(monkeypatch):
    _cloudflare(monkeypatch, 200, text="<html>a proxy</html>")
    assert _door() == "captcha_failed"


def test_the_report_names_no_secret_and_ends_with_a_good_answer_or_a_new_key(monkeypatch, settings, caplog):
    refusal = {"success": False, "error-codes": ["invalid-input-secret"]}
    _cloudflare(monkeypatch, 400, refusal)
    with caplog.at_level(logging.ERROR, logger="apps.accounts.turnstile"):
        _door()
    row = next(record for record in caplog.records if record.message == "turnstile_refused_by_cloudflare")
    assert (row.levelname, row.status, row.error_codes) == ("ERROR", 400, ["invalid-input-secret"])
    assert "secret-key" not in str(vars(row)) and "tok" not in row.error_codes
    assert "WARNING: Cloudflare refuses" in login_methods_status.protection_summary()
    _cloudflare(monkeypatch, 200, GOOD)
    assert _door() is None and not turnstile.refused_by_cloudflare()
    _cloudflare(monkeypatch, 400, refusal)
    _door()
    settings.TURNSTILE_SECRET_KEY = "corrected"
    assert not turnstile.refused_by_cloudflare()


def test_the_operator_mail_says_what_to_correct_and_where_to_get_in(monkeypatch):
    _cloudflare(monkeypatch, 403, {})
    _door()
    told = []
    monkeypatch.setattr(operator_alerts, "evaluate", lambda: {"backup": "ok", "scheduler": "ok"})
    monkeypatch.setattr(operator_alerts, "notify", told.append)
    assert operator_alerts.check()["captcha"] == "refused"
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: True)
    monkeypatch.setattr("apps.integrations.email.platform_mail_connection", lambda: (None, "server@example.org"))
    monkeypatch.setattr("config.locale_resolution.override_for", lambda **_: nullcontext())
    from apps.accounts.models import User

    monkeypatch.setattr(operator_alerts, "recipients", lambda: [User(email="owner@example.org")])
    (message,) = operator_alerts._messages(told[0])
    assert "TURNSTILE_SECRET_KEY" in message.body and "/control/" in message.body
    assert "scheduler and worker" not in message.body


def test_an_operator_always_gets_in_at_the_control_page():
    """A wrong key must not lock out the person who can correct it: this door never asks."""
    assert "admin:login" not in turnstile.CAPTCHA_ROUTES and "device-login" not in turnstile.CAPTCHA_ROUTES
    assert not any("passkey" in route or "social" in route for route in turnstile.CAPTCHA_ROUTES)
