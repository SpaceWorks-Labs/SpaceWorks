"""aud-security P2-F13, F14, F15, F18, F19, F21, F24: what the sign-in doors accept, say and record."""

from types import SimpleNamespace
from unittest import mock

import pytest
from django.test import RequestFactory
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.test import APIClient, APIRequestFactory

from apps.accounts import auth_cookies, ip_guard_signals, ip_rules, login_security_settings
from tests.accounts.reauth_helpers import force_recent_authenticate, session_token
from tests.return_helpers import make_user

LOGIN = "/api/v1/auth/login"
PROVIDER = "/api/v1/auth/social/providers/google"


@pytest.fixture
def registered(monkeypatch):
    monkeypatch.setattr(auth_cookies, "member_origin_is_registered", lambda origin: origin == "https://app.example")


# --- P2-F19: another site cannot sign this browser in ------------------------------


@pytest.mark.parametrize("origin", ["https://evil.example", "https://app.example.evil.example", "null"])
def test_a_sign_in_sent_by_another_site_is_refused(registered, origin):
    with pytest.raises(PermissionDenied):
        auth_cookies.assert_sign_in_origin(RequestFactory().post(LOGIN, HTTP_ORIGIN=origin))


@pytest.mark.parametrize("origin", [None, "https://app.example", "http://testserver"])
def test_our_own_pages_and_non_browsers_still_sign_in(registered, origin):
    extra = {"HTTP_ORIGIN": origin} if origin else {}
    auth_cookies.assert_sign_in_origin(RequestFactory().post(LOGIN, **extra))


def test_every_door_that_sets_the_session_cookie_from_a_typed_secret_checks_the_page():
    import inspect

    from apps.accounts import views_claim, views_login, views_mfa, views_phone

    for module in (views_claim, views_login, views_mfa, views_phone):
        assert "assert_sign_in_origin(request)" in inspect.getsource(module), module.__name__


@pytest.mark.django_db
def test_a_form_posted_by_another_site_sets_no_cookie():
    make_user("csrf-victim", password="pw-strong-123")
    response = APIClient().post(LOGIN, {"username": "csrf-victim", "password": "pw-strong-123"}, format="multipart",
                                HTTP_ORIGIN="https://evil.example")
    assert response.status_code == 403 and not response.cookies


# --- P2-F15: the SMS provider is never called while the answer is still open ---------


def test_the_code_is_texted_after_the_answer_is_written(monkeypatch):
    from apps.accounts import views_phone

    sent = []
    monkeypatch.setattr(views_phone, "_phone_login_available", lambda: True)
    monkeypatch.setattr(views_phone, "start_login",
                        lambda phone, *, later, **native: later(lambda: sent.append(phone)))
    view = views_phone.PhoneLoginStartView
    monkeypatch.setattr(view, "throttle_classes", [])
    monkeypatch.setattr(view, "authentication_classes", [])
    response = view.as_view()(APIRequestFactory().post("/", {"phone": "+14155552671"}, format="json"))
    assert response.status_code == 200 and sent == []
    response.close()
    assert sent == ["+14155552671"]


@pytest.mark.django_db
def test_issue_hands_the_send_over_instead_of_sending(monkeypatch):
    from apps.accounts import services_phone

    calls, later = [], []
    monkeypatch.setattr(services_phone, "send_sms", lambda **kw: calls.append(kw) or True)
    _challenge, handed_over = services_phone._issue(make_user("sms-later"), "+14155550123", "login", later=later.append)
    assert handed_over is True and calls == [] and len(later) == 1
    later[0]()
    assert calls[0]["to"] == "+14155550123"


# --- P2-F21: an IPv4-mapped rule matches the addresses it names ---------------------


@pytest.mark.parametrize("written, kept", [
    ("::ffff:203.0.113.0/120", "203.0.113.0/24"), ("::ffff:203.0.113.7", "203.0.113.7/32"),
    ("203.0.113.9/24", "203.0.113.0/24"), ("2001:db8::/48", "2001:db8::/48"),
])
def test_a_rule_is_stored_in_the_form_addresses_are_compared_in(written, kept):
    assert ip_rules.canonical_cidr(written) == kept == login_security_settings.normalize_cidr(written)


# --- P2-F18: a claim records the person's address ----------------------------------


def test_a_claim_records_the_address_every_rate_limit_uses(monkeypatch):
    from apps.accounts import views_claim

    monkeypatch.setattr("config.client_ip.get_throttle_client_ip", lambda request: "198.51.100.7")
    assert views_claim._redeemer_ip(RequestFactory().post("/", REMOTE_ADDR="172.18.0.5")) == "198.51.100.7"
    monkeypatch.setattr("config.client_ip.get_throttle_client_ip", lambda request: "not-an-address")
    assert views_claim._redeemer_ip(RequestFactory().post("/")) == "0.0.0.0"


# --- P2-F24: the superadmin page audits its own failures ----------------------------


@pytest.mark.parametrize("view_name, rows", [("admin:login", 1), ("auth-login", 0), (None, 0)])
def test_only_the_control_page_needs_the_receiver_to_audit(monkeypatch, view_name, rows):
    monkeypatch.setattr(ip_guard_signals, "_record", lambda request, identifier: None)
    request = RequestFactory().post("/control/login/")
    if view_name:
        request.resolver_match = SimpleNamespace(view_name=view_name)
    with mock.patch("apps.accounts.audit_events.record_auth_event") as record:
        ip_guard_signals.on_login_failed(None, credentials={"username": "root"}, request=request)
    assert record.call_count == rows
    if rows:
        meta = record.call_args.kwargs["meta"]
        assert meta["surface"] == "control" and "root" not in meta["username_hash"]


@pytest.mark.django_db
def test_a_wrong_control_password_writes_exactly_one_row(settings):
    from apps.audit.models import AuditLog

    settings.CONTROL_PLANE_PROXY = True
    APIClient().post("/control/login/", {"username": "nobody", "password": "wrong"}, REMOTE_ADDR="203.0.113.90")
    row = AuditLog.objects.get(action="auth.login_failed")
    assert row.actor_id is None and row.meta["surface"] == "control"


# --- P2-F14: the closed password door says one thing to everyone --------------------


def test_the_serializer_turns_every_failed_password_into_the_closed_answer(monkeypatch):
    from contextlib import nullcontext

    from apps.accounts import serializers_login

    monkeypatch.setattr(serializers_login.transaction, "atomic", nullcontext)
    serializer = serializers_login.LoginSerializer()
    failure = AuthenticationFailed("wrong", code="no_active_account")
    monkeypatch.setattr(serializer, "_validate_credentials", mock.Mock(side_effect=failure))
    monkeypatch.setattr("apps.accounts.login_methods.password_login_enabled", lambda: False)
    with pytest.raises(PermissionDenied):
        serializer.validate({})
    monkeypatch.setattr("apps.accounts.login_methods.password_login_enabled", lambda: True)
    with pytest.raises(AuthenticationFailed):
        serializer.validate({})


@pytest.mark.django_db
def test_staff_and_unknown_names_read_the_same_while_the_switch_is_off():
    from apps.accounts.models import PlatformLoginMethods
    from tests.return_helpers import make_member, make_space

    make_member("closed-door-staff", make_space("closed-door"))
    PlatformLoginMethods.objects.update_or_create(pk=1, defaults={"password_enabled": False})
    staff, unknown = (APIClient().post(LOGIN, {"username": name, "password": "wrong-pass-1"}, format="json")
                      for name in ("closed-door-staff", "closed-door-nobody"))
    assert staff.status_code == unknown.status_code == 403
    assert staff.data == unknown.data


# --- P2-F13: adding or removing a way in needs a fresh proof -------------------------


def _browser(user, *, proven):
    client = APIClient()
    if proven:
        force_recent_authenticate(client, user)
    else:
        client.force_authenticate(user, token=session_token(user))
    return client


@pytest.mark.django_db
def test_unlinking_a_provider_needs_recent_reauthentication():
    from apps.accounts.models_social import SocialIdentity

    user = make_user("unlink-step-up", password="pw-strong-123")
    SocialIdentity.objects.create(user=user, provider="google", provider_sub="step-up")
    refused = _browser(user, proven=False).delete(PROVIDER)
    assert (refused.status_code, refused.data["code"]) == (403, "recent_reauth_required")
    assert SocialIdentity.objects.filter(user=user).exists()
    assert _browser(user, proven=True).delete(PROVIDER).status_code == 204


@pytest.mark.django_db
@pytest.mark.parametrize("method, path, body", [
    ("post", "/api/v1/auth/social/providers",
     {"provider": "google", "id_token": "t", "nonce": "n" * 32, "client_platform": "web"}),
    ("post", "/api/v1/auth/social/link/callback", {"code": "c", "state": "s" * 32, "nonce": "n" * 32}),
    ("post", "/api/v1/auth/phone/link/start", {"phone": "+14155552671"}),
    ("post", "/api/v1/auth/phone/link/confirm", {"phone": "+14155552671", "code": "123456"}),
    ("delete", "/api/v1/auth/phone", None),
])
def test_every_way_in_needs_recent_reauthentication(method, path, body):
    client = _browser(make_user("link-step-up", password="pw-strong-123"), proven=False)
    response = getattr(client, method)(path, body, format="json")
    assert (response.status_code, response.data["code"]) == (403, "recent_reauth_required")


# --- R7: a password set on the user page ends the account's sessions ----------------


@pytest.mark.django_db
def test_a_password_set_on_the_control_user_page_ends_every_session(client):
    from django.urls import reverse

    from apps.accounts.models import User
    from apps.accounts.models_mfa import UserMFA
    from apps.audit.models import AuditLog
    from tests.accounts.mfa_helpers import force_mfa_login
    from tests.accounts.test_reauthentication_control_links import PASSWORD, verify_control

    root = User.objects.create_superuser(username="r7-root", password=PASSWORD)
    target = make_user("r7-target", password=PASSWORD)
    generation = target.credential_generation
    intruder = APIClient(HTTP_ORIGIN="http://localhost:5000")
    signed_in = intruder.post(LOGIN, {"username": "r7-target", "password": PASSWORD}, format="json")
    assert signed_in.status_code == 200, signed_in.data
    intruder.credentials(HTTP_AUTHORIZATION=f"Bearer {signed_in.data['access']}")
    assert intruder.get("/api/v1/auth/me").status_code == 200
    force_mfa_login(client, root)
    verify_control(client, root)
    new = "Replacement account password 918!"
    form = {"password1": new, "password2": new, "set_usable_password": "true"}
    assert client.post(reverse("admin:auth_user_password_change", args=[target.pk]), form).status_code == 302
    target.refresh_from_db()
    assert target.check_password(new) and target.credential_generation == generation + 1
    assert intruder.get("/api/v1/auth/me").status_code == 401
    assert intruder.post("/api/v1/auth/refresh", {}, format="json", HTTP_X_REFRESH_CSRF="1").status_code == 401
    row = AuditLog.objects.get(action="user.password_changed", target_id=str(target.pk))
    assert (row.actor_id, row.meta) == (root.pk, {"via": "control"})
    # The superadmin's own page: their other sessions end, this browser stays signed in. The first save gave this
    # browser a new session key, so the fresh proof is asked for again.
    asked = client.post(reverse("admin:auth_user_password_change", args=[root.pk]), form)
    assert asked.status_code == 302 and "/mfa/reauth/" in asked.url
    root.refresh_from_db()
    assert not root.check_password(new)
    UserMFA.objects.filter(user=root).update(last_step=-1)  # the same 30 seconds: a code counts once
    verify_control(client, root)
    assert client.post(reverse("admin:auth_user_password_change", args=[root.pk]), form).status_code == 302
    root.refresh_from_db()
    assert root.check_password(new)
    assert client.get(reverse("admin:accounts_user_changelist")).status_code == 200


@pytest.mark.parametrize("own", [False, True])
def test_a_password_set_by_the_superadmin_revokes_audits_and_alerts(monkeypatch, own):
    from apps.accounts import control_password

    steps = []
    root = SimpleNamespace(pk=1)
    target = SimpleNamespace(pk=1 if own else 2, credential_generation=7)

    def revoke(user, *, reason, actor):
        steps.append(("revoked", user.pk, reason, actor.pk))
        user.credential_generation += 1

    monkeypatch.setattr(control_password, "revoke_sessions_only", revoke)
    monkeypatch.setattr(control_password.audit, "record",
                        lambda actor, action, **kw: steps.append(("audit", action, kw["target"].pk, kw["meta"])))
    monkeypatch.setattr(control_password.security_alerts, "password_changed", lambda user: steps.append(("alert", user.pk)))
    monkeypatch.setattr(control_password.device_memory, "lookup", lambda _request, user: f"device-{user.pk}")
    monkeypatch.setattr(control_password.device_memory, "restore", lambda device: steps.append(("device", device)))
    class Session(dict):
        def cycle_key(self):
            steps.append(("new session key",))

    request = SimpleNamespace(user=root, session=Session(credential_generation=7))
    control_password.password_was_set(request, target)
    assert steps == [("revoked", target.pk, "account.password_changed", 1),
                     ("audit", "user.password_changed", target.pk, {"via": "control"}),
                     ("device", "device-1" if own else None), ("alert", target.pk),
                     *([("new session key",)] if own else [])]
    # Only the superadmin's own browser moves along with their own new password.
    assert request.session["credential_generation"] == (8 if own else 7)
