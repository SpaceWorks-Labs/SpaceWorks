"""Decision 2260 (aud-security P2-F17): whom the CAPTCHA rule covers, without a database."""

import pytest
from django.test import RequestFactory

from apps.accounts import turnstile
from apps.accounts.passkeys import rp_id

APP = "https://app.example"


@pytest.fixture(autouse=True)
def deployment(settings, monkeypatch):
    settings.TURNSTILE_SITE_KEY = settings.TURNSTILE_SECRET_KEY = "key"
    settings.TURNSTILE_HOSTNAMES, settings.PLATFORM_STAFF_ORIGINS = [], ["https://staff.example"]
    settings.PUBLIC_APP_BASE_URL, settings.ALLOWED_HOSTS = APP, ["*"]
    monkeypatch.setattr(rp_id, "_verified_custom_origin", lambda origin: origin == "https://lab.example")


def ask(route="auth-login", origin=None, host="api.example"):
    extra = {} if origin is None else {"HTTP_ORIGIN": origin}
    return turnstile.token_hosts(RequestFactory().post("/", HTTP_HOST=host, **extra), route)


def test_a_page_of_ours_needs_a_token_from_that_page():
    assert ask(origin=APP) == {"app.example"}
    assert ask(origin="https://lab.example") == {"lab.example"}


@pytest.mark.parametrize("origin", [None, "null", "https://evil.example"])
def test_no_trusted_origin_needs_a_token_from_one_of_our_pages(settings, origin):
    assert ask(origin=origin) == {"app.example", "staff.example"}
    assert ask(origin=origin, host="lab.example") == {"app.example", "staff.example", "lab.example"}
    settings.TURNSTILE_HOSTNAMES = ["App.Example"]
    assert ask(origin=origin) == {"app.example"}


@pytest.mark.parametrize("route", sorted(set(turnstile.CAPTCHA_ROUTES) - turnstile.WEB_ONLY_ROUTES))
def test_a_route_the_phone_apps_share_asks_only_when_an_origin_is_named(route):
    assert ask(route) == frozenset()
    assert ask(route, origin="https://evil.example") == {"app.example", "staff.example"}


def test_other_routes_and_an_unconfigured_deployment_never_ask(settings):
    assert ask("device-login") == frozenset()
    settings.TURNSTILE_SECRET_KEY = ""
    assert ask() == frozenset()


def test_the_space_rule_follows_the_page_or_the_address_called():
    build = RequestFactory().post
    assert turnstile.page_host(build("/", HTTP_HOST="api.example", HTTP_ORIGIN="https://lab.example")) == "lab.example"
    assert turnstile.page_host(build("/", HTTP_HOST="lab.example:8443")) == "lab.example"
