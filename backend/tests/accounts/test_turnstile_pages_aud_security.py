"""aud-security r3 R3: a page that is missing from ``TURNSTILE_HOSTNAMES`` is asked too, and the owner is told."""

import json
from types import SimpleNamespace

import pytest
from django.test import RequestFactory

from apps.accounts import ip_guard, ip_rules, secret_guess, turnstile, turnstile_checks
from apps.accounts.ip_guard_middleware import LoginIPGuardMiddleware
from apps.accounts.passkeys import rp_id

APP, LAB = "https://app.example", "https://lab.example"


@pytest.fixture(autouse=True)
def deployment(settings, monkeypatch):
    settings.TURNSTILE_SITE_KEY = settings.TURNSTILE_SECRET_KEY = "key"
    settings.TURNSTILE_HOSTNAMES, settings.TURNSTILE_AFTER_FAILURES = ["App.Example"], 3
    settings.PLATFORM_STAFF_ORIGINS, settings.PUBLIC_APP_BASE_URL = ["https://staff.example"], APP
    settings.ALLOWED_HOSTS = ["*"]
    monkeypatch.setattr(rp_id, "_verified_custom_origin", lambda origin: origin == LAB)
    monkeypatch.setattr(ip_rules, "active_rules", lambda: [])
    monkeypatch.setattr(ip_guard, "active_block", lambda source: None)
    monkeypatch.setattr(ip_guard, "device_bypasses_auto_block", lambda request: False)
    monkeypatch.setattr(ip_guard, "failures", lambda source, name: 3)
    monkeypatch.setattr(secret_guess, "network_spent", lambda request: False)
    monkeypatch.setattr(turnstile, "space_mode", lambda host: "off")
    monkeypatch.setattr("apps.accounts.sign_in_target.account_for", lambda payload, request: None)


def _answer(origin=None):
    request = RequestFactory().post("/", '{"username": "ada"}', content_type="application/json",
                                    **({"HTTP_ORIGIN": origin} if origin else {}))
    request.resolver_match = SimpleNamespace(view_name="auth-login")

    def view(request):
        raise AssertionError("never called")

    view.login_ip_guard = True
    return LoginIPGuardMiddleware(lambda request: None).process_view(request, view, (), {})


@pytest.mark.parametrize("origin", [LAB, "https://staff.example"])
def test_an_unlisted_page_of_ours_is_asked_and_sent_to_a_listed_one(origin):
    body = json.loads(_answer(origin).content)
    assert (body["code"], body["turnstile_page"]) == ("captcha_required", APP)


@pytest.mark.parametrize("origin", [APP, None, "https://evil.example"])
def test_nobody_else_is_sent_anywhere(origin):
    body = json.loads(_answer(origin).content)
    assert body["code"] == "captcha_required" and "turnstile_page" not in body


def test_before_the_failures_an_unlisted_page_signs_in_as_usual(monkeypatch):
    monkeypatch.setattr(ip_guard, "failures", lambda source, name: 2)
    assert _answer(LAB) is None


def test_an_unlisted_page_under_a_block_is_asked_instead_of_refused(monkeypatch):
    monkeypatch.setattr(ip_guard, "active_block", lambda source: SimpleNamespace(blocked_until=None))
    assert json.loads(_answer(LAB).content)["turnstile_page"] == APP


def test_the_token_of_an_unlisted_page_does_not_count():
    request = RequestFactory().post("/", HTTP_ORIGIN=LAB)
    assert turnstile.token_hosts(request, "auth-login") == {"app.example"}


def test_a_listed_page_of_a_space_is_named_when_no_page_of_ours_is_listed(settings):
    settings.TURNSTILE_HOSTNAMES = ["b.example", "a.example"]
    request = RequestFactory().post("/", HTTP_ORIGIN=APP)
    assert turnstile.other_page(request, turnstile.token_hosts(request, "auth-login")) == "https://a.example"


def test_the_check_names_a_page_that_is_missing_from_the_list(settings):
    found = turnstile_checks.check_turnstile_pages()
    assert [item.id for item in found] == ["accounts.W011"] and "staff.example" in found[0].msg
    settings.TURNSTILE_HOSTNAMES = ["app.example", "STAFF.example"]
    assert turnstile_checks.check_turnstile_pages() == []
    settings.TURNSTILE_HOSTNAMES = []
    assert turnstile_checks.check_turnstile_pages() == []


def test_the_check_says_when_no_page_address_is_set(settings):
    settings.PUBLIC_APP_BASE_URL, settings.PLATFORM_STAFF_ORIGINS = "", []
    assert [item.id for item in turnstile_checks.check_turnstile_pages()] == ["accounts.W012"]
    settings.TURNSTILE_SITE_KEY = settings.TURNSTILE_SECRET_KEY = ""
    assert turnstile_checks.check_turnstile_pages() == []


def test_the_checks_run_at_start_up():
    from django.core.checks.registry import registry

    names = {check.__name__ for check in registry.get_checks()}
    assert {"check_turnstile_pages", "check_turnstile_space_domains"} <= names


@pytest.mark.django_db
def test_the_check_names_a_verified_space_domain_that_is_missing():
    from apps.makerspaces.models import Makerspace

    for slug, status in (("lab", Makerspace.DomainStatus.VERIFIED), ("wait", Makerspace.DomainStatus.PENDING)):
        Makerspace.objects.create(name=slug, slug=slug, frontend_domain=f"{slug}.example", frontend_domain_status=status)
    found = turnstile_checks.check_turnstile_space_domains(databases=["default"])
    assert [item.id for item in found] == ["accounts.W011"] and "lab.example" in found[0].msg
