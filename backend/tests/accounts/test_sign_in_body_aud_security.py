"""aud-security r3 R1: no spelling of a sign-in body hides the account it names from the limits."""

import json
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.test import RequestFactory
from django.urls import reverse
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.accounts import ip_guard, ip_rules, secret_guess, sign_in_target
from apps.accounts.ip_guard_middleware import LoginIPGuardMiddleware

DOORS = sorted(sign_in_target.FIELD_BY_ROUTE)
JSON_DOORS = [route for route in DOORS if route != "admin:login"]


@pytest.fixture(autouse=True)
def guard(settings, monkeypatch):
    settings.TURNSTILE_SITE_KEY = settings.TURNSTILE_SECRET_KEY = ""
    monkeypatch.setattr(ip_rules, "active_rules", lambda: [])
    monkeypatch.setattr(ip_guard, "active_block", lambda source: None)
    cache.clear()
    yield
    cache.clear()


def _request(route, payload, content_type="application/json", **extra):
    request = RequestFactory().generic("POST", "/", payload, content_type=content_type, **extra)  # the bytes, never re-encoded
    request.resolver_match = SimpleNamespace(view_name=route)
    return request


def _answer(request):
    def view(request):
        raise AssertionError("never called")

    view.login_ip_guard = True
    return LoginIPGuardMiddleware(lambda request: None).process_view(request, view, (), {})


def _named(route, **extra):
    return json.dumps({sign_in_target.FIELD_BY_ROUTE[route]: "ada", **extra})


@pytest.mark.parametrize("route", JSON_DOORS)
def test_a_padded_body_is_refused_at_every_door(route):
    assert _answer(_request(route, _named(route))) is None
    letters = 17_000 if route != "device-login" else 132_000
    refused = _answer(_request(route, _named(route, x="x" * letters)))
    assert (refused.status_code, json.loads(refused.content)["code"]) == (413, "payload_too_large")


def test_a_phone_may_send_the_longest_documented_attestation_proof():
    proof = {"type": "play_integrity", "token": "t" * 65536}
    request = _request("device-login", _named("device-login", attestation=proof))
    assert _answer(request) is None
    assert sign_in_target.identifier_in(sign_in_target.body(request), request) == "ada"


@pytest.mark.parametrize("route", DOORS)
@pytest.mark.parametrize("content_type", ["application/*", "*/*", "text/json", "application/vnd.api+json", ""])
def test_another_content_type_is_refused_at_every_door(route, content_type):
    refused = _answer(_request(route, _named(route), content_type))
    assert refused.status_code == 415
    if route != "admin:login":
        assert json.loads(refused.content)["code"] == "unsupported_media_type"


def test_a_form_an_empty_body_and_a_door_that_names_nobody_are_not_refused():
    form = "application/x-www-form-urlencoded"
    assert _answer(_request("auth-login", "username=ada", form)) is None
    assert _answer(_request("auth-login", "", "")) is None
    assert _answer(_request("social-google", "x" * 17_000, "application/*")) is None


@pytest.mark.parametrize("route", ["auth-login", "device-login"])
@pytest.mark.parametrize("payload, content_type", [
    (b'{"username": 20231234}', "application/json"),
    (json.dumps({"username": "20231234"}).encode("utf-16"), "application/json; charset=utf-16"),
    ('{"username": "+ADI-0231234"}'.encode(), "application/json; charset=utf-7"),
    (b"username=20231234", "application/x-www-form-urlencoded"),
])
def test_every_spelling_the_route_reads_spends_and_meets_the_same_budget(monkeypatch, route, payload, content_type):
    monkeypatch.setitem(sign_in_target._LOOKUPS, "username", lambda value, payload, request: None)
    raw = _request(route, payload, content_type)
    assert _answer(raw) is None
    drf = Request(raw, parsers=[parser() for parser in APIView.parser_classes])
    drf.user = AnonymousUser()
    assert str(drf.data["username"]) == "20231234"
    assert sign_in_target.counted_name(sign_in_target.body(raw), raw) == "20231234"
    view, throttle = SimpleNamespace(guess_kind=secret_guess.DOOR), secret_guess.SecretGuessThrottle()
    assert throttle.allow_request(drf, view)
    for number in range(secret_guess.ACCOUNT_LIMITS[secret_guess.DOOR]):
        secret_guess.record(RequestFactory().post("/", REMOTE_ADDR=f"198.51.100.{number}"), "20231234", secret_guess.DOOR)
    assert not throttle.allow_request(drf, view)


@pytest.mark.django_db
@pytest.mark.parametrize("door", ["auth-login", "device-login"])
def test_the_password_doors_answer_413_415_and_429(client, door):
    path = reverse(door)
    padded = json.dumps({"username": "ada", "x": "x" * 132_000})
    assert client.post(path, padded, content_type="application/json").status_code == 413
    assert client.post(path, '{"username": "ada"}', content_type="application/*").status_code == 415
    for number in range(secret_guess.ACCOUNT_LIMITS[secret_guess.DOOR]):
        secret_guess.record(RequestFactory().post("/", REMOTE_ADDR=f"198.51.100.{number}"), "20231234", secret_guess.DOOR)
    spent = client.post(path, '{"username": 20231234, "password": "wrong"}', content_type="application/json")
    assert spent.status_code == 429
