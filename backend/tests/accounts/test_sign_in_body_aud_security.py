"""aud-security r3 R1: no spelling of a sign-in body hides the account it names from the limits."""

import json
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.test import RequestFactory
from django.urls import resolve, reverse
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.accounts import audit_events, ip_guard, ip_rules, secret_guess, sign_in_target
from apps.accounts.ip_guard_middleware import LoginIPGuardMiddleware
from apps.accounts.serializers import LoginSerializer
from apps.accounts.serializers_attestation import AttestationPayloadField
from apps.accounts.serializers_device import DeviceLoginSerializer
from apps.accounts.throttles import DeviceLoginUserThrottle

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
    letters = 132_000 if route in sign_in_target.PROOF_ROUTES else 17_000
    refused = _answer(_request(route, _named(route, x="x" * letters)))
    assert (refused.status_code, json.loads(refused.content)["code"]) == (413, "payload_too_large")


@pytest.mark.parametrize("route", ["device-login", "auth-phone-login-confirm", "auth-account-restore-phone"])
def test_a_phone_may_send_the_longest_documented_attestation_proof(route):
    proof = {"type": "play_integrity", "token": "t" * 65536}
    request = _request(route, _named(route, attestation=proof))
    assert _answer(request) is None
    assert sign_in_target.identifier_in(sign_in_target.body(request), request) == "ada"


def test_every_door_whose_request_takes_a_proof_has_the_larger_limit():
    """aud-security r4 R1: the list is compared with the request each door documents."""
    takes = set()
    for route in JSON_DOORS:
        post = resolve(reverse(route)).func.cls.post
        schema = post.kwargs["schema"]()
        schema.view = SimpleNamespace(determine_version=lambda *args: (None, None), request=None, kwargs={})
        schema.method = "POST"
        serializer = schema.get_request_serializer()
        fields = getattr(serializer, "_declared_fields", None) or getattr(serializer, "fields", {})
        if any(isinstance(field, AttestationPayloadField) for field in fields.values()):
            takes.add(route)
    assert takes == sign_in_target.PROOF_ROUTES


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


@pytest.mark.parametrize("route, throttles, serializer", [
    ("auth-login", (), LoginSerializer), ("device-login", (DeviceLoginUserThrottle,), DeviceLoginSerializer)])
@pytest.mark.parametrize("name", ["\\ud800", "ada\\udc00", "ada\\u0000"])
def test_a_name_that_is_no_text_is_refused_and_counted_but_never_crashes(
        settings, monkeypatch, route, throttles, serializer, name):
    """aud-security r4 R2: half of a surrogate pair broke the key of every limit, an answer 500 from anyone."""
    settings.TURNSTILE_SITE_KEY = settings.TURNSTILE_SECRET_KEY = "key"
    settings.PUBLIC_APP_BASE_URL = "https://app.example"
    settings.TURNSTILE_HOSTNAMES = []
    monkeypatch.setattr("apps.accounts.passkeys.rp_id._verified_custom_origin", lambda origin: False)
    monkeypatch.setattr("apps.accounts.turnstile.space_mode", lambda host: "off")
    raw = _request(route, '{"username": "%s", "password": "x"}' % name, REMOTE_ADDR="203.0.113.9")
    assert _answer(raw) is None
    drf = Request(raw, parsers=[parser() for parser in APIView.parser_classes])
    drf.user = AnonymousUser()
    typed = drf.data["username"]
    assert all(throttle().allow_request(drf, None) for throttle in throttles)
    assert secret_guess.SecretGuessThrottle().allow_request(drf, SimpleNamespace(guess_kind=secret_guess.DOOR))
    assert ip_guard._read(secret_guess._account_key(secret_guess.DOOR, typed)) == 1
    assert ip_guard._read(secret_guess._network_key(raw)) == 1
    asked = serializer(data=drf.data, context={"request": drf})
    assert not asked.is_valid() and "username" in asked.errors
    assert audit_events.fingerprint(typed)


@pytest.mark.django_db
@pytest.mark.parametrize("door", ["auth-login", "device-login"])
def test_the_password_doors_answer_400_to_a_name_that_is_no_text(client, door):
    sent = client.post(reverse(door), '{"username": "\\ud800", "password": "x"}', content_type="application/json")
    assert sent.status_code == 400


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
