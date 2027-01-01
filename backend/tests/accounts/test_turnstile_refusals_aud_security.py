"""aud-security r4: only a real outage of Cloudflare lets a sign-in through; a refusal of our key is told (no database)."""

import json
import logging
from contextlib import nullcontext
from types import SimpleNamespace

import httpx
import pytest
from django.core.cache import cache
from django.test import RequestFactory

from apps.accounts import captcha_refusals, ip_guard, ip_guard_middleware, ip_rules, login_methods_status, turnstile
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
    answer = ip_guard_middleware._captcha(request, SimpleNamespace(address=None, key="k", countable=False), "login", HOSTS)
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
    monkeypatch.setattr("config.locale_resolution.override_for", lambda *_rest, **_: nullcontext())
    from apps.accounts.models import User

    monkeypatch.setattr(operator_alerts, "recipients", lambda: [User(email="owner@example.org")])
    (message,) = operator_alerts._messages(told[0])
    assert "TURNSTILE_SECRET_KEY" in message.body and "/control/" in message.body
    assert "scheduler and worker" not in message.body


def test_an_operator_always_gets_in_at_the_control_page():
    """A wrong key must not lock out the person who can correct it: this door never asks."""
    assert "admin:login" not in turnstile.CAPTCHA_ROUTES and "device-login" not in turnstile.CAPTCHA_ROUTES
    assert not any("passkey" in route or "social" in route for route in turnstile.CAPTCHA_ROUTES)


# --- r5 R2: a flood of made-up tokens does not become a flood of questions to Cloudflare ---


@pytest.fixture
def school(monkeypatch):
    """``ask(name, address)`` tries one token at the door; ``asked`` counts the questions to Cloudflare."""
    monkeypatch.setattr(ip_rules, "decision", lambda address: (None, None))
    monkeypatch.setattr(ip_guard, "device_bypasses_auto_block", lambda request: False)
    monkeypatch.setattr(captcha_refusals, "time", SimpleNamespace(time=lambda: 6_000_100.0))
    asked = []

    def ask(name, address="203.0.113.9", token="made-up"):
        request = RequestFactory().post("/", json.dumps({"username": name}), content_type="application/json",
                                        REMOTE_ADDR=address, HTTP_X_TURNSTILE_TOKEN=token)
        request.resolver_match = SimpleNamespace(view_name="auth-login")
        return ip_guard_middleware._captcha(request, ip_guard.client_source(request), "login", HOSTS)

    def handler(request):
        asked.append(1)
        good = b"response=good" in request.content
        return httpx.Response(200, json=GOOD if good else {"success": False, "error-codes": ["invalid-input-response"]})

    monkeypatch.setattr(turnstile, "_transport", lambda: httpx.MockTransport(handler))
    return SimpleNamespace(ask=ask, asked=asked)


def _flood(school):
    for _ in range(captcha_refusals.NETWORK_LIMIT):
        assert school.ask("victim").status_code == 400
    school.asked.clear()


def test_past_the_limit_the_door_waits_and_cloudflare_is_not_asked(school):
    _flood(school)
    answer = school.ask("victim")
    assert (answer.status_code, json.loads(answer.content)["code"]) == (429, "ip_blocked")
    assert answer["Retry-After"] == str(600 - 6_000_100 % 600) and not school.asked
    assert school.ask("victim", address="198.51.100.7").status_code == 400 and school.asked == [1]


def test_the_others_behind_the_same_address_still_get_in(school):
    _flood(school)
    assert school.ask("pupil", token="good") is None
    assert [school.ask("teacher").status_code for _ in range(4)] == [400, 400, 400, 429]


def test_invented_names_end_at_the_ceiling(school):
    codes = [school.ask(f"name-{number}").status_code for number in range(captcha_refusals.NETWORK_CEILING + 5)]
    assert codes == [400] * captcha_refusals.NETWORK_CEILING + [429] * 5
    assert len(school.asked) == captcha_refusals.NETWORK_CEILING


@pytest.mark.parametrize("exempt", ["rule", "device"])
def test_an_allowed_network_and_a_remembered_device_are_still_asked(monkeypatch, school, exempt):
    _flood(school)
    if exempt == "rule":
        monkeypatch.setattr(ip_rules, "decision", lambda address: ("allow", None))
    else:
        monkeypatch.setattr(ip_guard, "device_bypasses_auto_block", lambda request: True)
    assert school.ask("victim", token="good") is None


def test_our_own_wrong_key_and_an_outage_count_against_nobody(monkeypatch, school):
    for status, body in ((400, {"success": False, "error-codes": ["invalid-input-secret"]}), (503, {})):
        _cloudflare(monkeypatch, status, body)
        for _ in range(captcha_refusals.NETWORK_LIMIT + 1):
            answer = school.ask("victim")
            assert answer is None or answer.status_code == 400


def test_without_the_cache_nothing_is_refused(monkeypatch, school):
    def down(*_args, **_kwargs):
        raise ConnectionError("cache")

    _flood(school)
    monkeypatch.setattr(ip_guard, "cache", SimpleNamespace(add=down, incr=down, get=down))
    assert school.ask("victim").status_code == 400
