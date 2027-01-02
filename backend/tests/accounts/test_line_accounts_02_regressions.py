from unittest.mock import create_autospec
from datetime import timedelta
from importlib import import_module
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.db import OperationalError, transaction
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework.views import APIView

from apps.accounts import (
    security_alert_delivery,
    security_alerts,
    security_not_me,
    security_signals,
    services_password_reset_drain as drain,
    services_phone,
    services_registration,
    services_registration_release as registration,
    services_device_tokens,
    social_google,
    social_hosted_idp,
    social_jwt,
    social_nonces,
    social_oidc,
    staff_network,
    throttles,
)
from apps.accounts.models import SecurityAlert, User
from apps.accounts.models_phone import PhoneChallengePurpose, PhoneVerificationChallenge
from apps.accounts.schemas_auth import LoginRequestSerializer
from apps.accounts.services_password_reset import request_password_reset


def test_login_schema_describes_the_platform_email_exception():
    field = LoginRequestSerializer.fields["username"]
    assert "an email no person account holds" in field.help_text


def test_account_route_operations_have_summaries():
    modules = {
        "security_activity", "views_account_deletion", "views_account_merge", "views_account_restore",
        "views_device", "views_github", "views_hosted_idp", "views_mfa", "views_mobile_associations",
        "views_oidc_browser", "views_reauthentication", "views_registration", "views_self_service",
        "views_social_identities", "views_social_link_browser", "views_social_login",
    }
    generator = SchemaGenerator()
    factory = APIRequestFactory()
    for name in sorted(modules):
        module = import_module(f"apps.accounts.{name}")
        for cls in vars(module).values():
            if not isinstance(cls, type) or cls.__module__ != module.__name__ or not issubclass(cls, APIView):
                continue
            for action in ("get", "post", "put", "patch", "delete"):
                if action not in cls.http_method_names or not hasattr(cls, action):
                    continue
                method = action.upper()
                view = generator.create_view(cls.as_view(), method)
                view.request = view.initialize_request(factory.generic(method, "/"))
                view.kwargs = {}
                view.schema.method = method
                assert view.schema.get_summary(), (cls.__name__, method)


@pytest.mark.django_db
def test_alert_refuses_a_message_with_a_previous_mailbox():
    user = User.objects.create_user(
        "alert-address", email="current@example.test", email_verified_at=timezone.now(),
    )
    attempt = uuid4()
    alert = SecurityAlert.objects.create(
        user=user, kind="mfa_changed", nonce_digest="pending",
        attempt_id=attempt, delivery_state="sending", expires_at=timezone.now() + timedelta(days=1),
    )
    log = SimpleNamespace(
        text_body="in-memory alert", source_id=str(alert.pk), recipient_id=user.pk,
        source_metadata={"attempt_id": str(attempt)}, to_email="previous@example.test",
    )
    assert security_alert_delivery.prepare(log) is False
    log.to_email = user.email
    assert security_alert_delivery.prepare(log) is True


@pytest.mark.django_db
def test_alert_erased_during_delivery_needs_no_finalization(monkeypatch):
    user = User.objects.create_user(
        "alert-retained", email="current@example.test", email_verified_at=timezone.now(),
    )
    alert = SecurityAlert.objects.create(
        user=user, kind="mfa_changed", nonce_digest="pending",
        expires_at=timezone.now() + timedelta(days=1),
    )
    monkeypatch.setattr("apps.integrations.notification_cutover.sending_allowed", lambda: True)

    def send(**kwargs):
        SecurityAlert.objects.filter(pk=alert.pk).delete()
        return SimpleNamespace(status="sent")

    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", send)
    assert security_alert_delivery.deliver(alert.pk) is False
    assert not SecurityAlert.objects.filter(pk=alert.pk).exists()


@pytest.mark.django_db
def test_not_me_refuses_uniformly_if_the_owner_has_disappeared(monkeypatch):
    monkeypatch.setattr(security_not_me, "_payload", lambda token: (1, "checked"))
    monkeypatch.setattr(security_not_me, "_live", lambda *args, **kwargs: SimpleNamespace(user_id=0))
    with pytest.raises(security_not_me.SecurityAlertUsed) as error:
        security_not_me.use("unused", SimpleNamespace())
    assert (error.value.status_code, error.value.detail["code"]) == (400, "security_alert_used")


@pytest.mark.django_db
def test_lockout_alert_window_is_checked_under_the_user_lock(monkeypatch):
    user = User.objects.create_user("alert-lockout")
    original = User.objects.select_for_update
    lock = Mock(wraps=original)
    monkeypatch.setattr(User.objects, "select_for_update", lock)

    assert security_alerts.account_locked(user) is not None
    lock.assert_called_once_with(no_key=True)
    assert security_alerts.account_locked(user) is None
    assert SecurityAlert.objects.filter(user=user, kind="lockout").count() == 1


@pytest.mark.django_db(transaction=True)
def test_post_commit_mfa_signal_lookup_failure_does_not_interrupt_following_callbacks(monkeypatch):
    user = User.objects.create_user("mfa-alert-callback")
    following = Mock()
    with monkeypatch.context() as patch, transaction.atomic():
        security_signals.send_mfa_changed(user, security_signals.TOTP_ENABLED)
        patch.setattr(User.objects, "filter", Mock(side_effect=OperationalError("unavailable")))
        transaction.on_commit(following)
    following.assert_called_once_with()


@pytest.mark.django_db
def test_phone_link_refuses_an_existing_unverified_assignment():
    number = "+14155552671"
    now = timezone.now()
    User.objects.create_user("held-number", phone_e164=number)
    claimant = User.objects.create_user("phone-claimant")
    challenge = PhoneVerificationChallenge.objects.create(
        user=claimant, purpose=PhoneChallengePurpose.LINK, phone_e164=number,
        code_digest=services_phone._digest("012345", number), expires_at=now + timedelta(minutes=5),
    )
    with pytest.raises(serializers.ValidationError) as error:
        services_phone.confirm_link(claimant, number, "012345")
    assert (error.value.status_code, error.value.detail["phone"][0].code) == (400, "invalid")
    assert str(error.value.detail["phone"][0]) == "That number is already linked to another account."
    claimant.refresh_from_db()
    challenge.refresh_from_db()
    assert claimant.phone_e164 == ""
    assert challenge.consumed_at is not None


@pytest.mark.django_db
def test_recovery_worker_cannot_prepare_or_finalize_at_the_lease_boundary(monkeypatch):
    monkeypatch.setattr(drain, "email_enabled", lambda: True)
    email = "reset-lease@example.test"
    User.objects.create_user("reset-lease", email=email)
    now = timezone.now()
    request_password_reset(email, now=now)
    old, = drain.claim_pending_envelopes(now=now)
    boundary = now + drain.CLAIM_LEASE
    assert drain.prepare_delivery(old, now=boundary) is None
    current, = drain.claim_pending_envelopes(now=boundary)
    assert drain.prepare_delivery(current, now=boundary) is not None
    assert drain.finalize_delivery(current, delivered=True, now=boundary + drain.CLAIM_LEASE) is False
    assert drain.expire_delivery_leases(now=boundary + drain.CLAIM_LEASE) == 1


@pytest.mark.django_db
def test_stale_signup_with_elevated_authority_is_retained(monkeypatch):
    user = User.objects.create_user(
        "legacy-authority", self_registered_at=timezone.now() - timedelta(days=2),
    )
    monkeypatch.setattr("apps.accounts.staff_identity.has_elevated_authority", lambda actor: actor.pk == user.pk)
    assert registration._self_registration_is_releasable(user, timezone.now()) is False


def test_google_verification_refuses_a_different_unicode_nonce(monkeypatch):
    monkeypatch.setattr(social_google, "decode_rs256_token", lambda *args, **kwargs: {
        "sub": "provider-subject", "nonce": "é",
    })
    with pytest.raises(social_jwt.SocialTokenError, match="Invalid social identity token"):
        social_google.verify_google_token("irrelevant", nonce="browser-nonce", audience="test-client")


@pytest.mark.parametrize("stamp", [float("inf"), float("nan"), 10**20])
def test_hosted_verification_refuses_unrepresentable_timestamps(stamp):
    with pytest.raises(social_jwt.SocialTokenError, match="Invalid social identity token"):
        social_hosted_idp._timestamp(stamp)


def test_jwt_decoder_conversion_error_is_a_token_refusal(monkeypatch):
    monkeypatch.setattr(social_jwt.jwt, "get_unverified_header", lambda raw: {"alg": "RS256", "kid": "provider-key"})
    monkeypatch.setattr(social_jwt, "_key_for_kid", lambda *args, **kwargs: object())
    monkeypatch.setattr(social_jwt.jwt, "decode", Mock(side_effect=OverflowError))
    with pytest.raises(social_jwt.SocialTokenError, match="Invalid social identity token"):
        social_jwt.decode_rs256_token(
            "irrelevant", provider="dummy", jwks_url="https://identity.example.test/jwks",
            issuer="https://identity.example.test", audience="test-client",
        )


def test_malformed_origin_is_unusable():
    assert social_nonces.request_origin(SimpleNamespace(headers={"Origin": "https://["})) == ""


def test_provider_audience_comparison_rejects_nonmatching_unicode():
    assert social_nonces._audience_is_allowed("áudience", ["audience"]) is False


def test_generic_oidc_refuses_nonmatching_unicode_nonce(monkeypatch):
    monkeypatch.setattr(social_oidc, "decode_rs256_token", lambda *args, **kwargs: {
        "sub": "provider-subject", "nonce": "é",
    })
    provider = SimpleNamespace(provider_key="oidc:test", jwks_url="https://example.test/keys",
                               issuer="https://example.test", client_id="client")
    with pytest.raises(social_jwt.SocialTokenError, match="Invalid social identity token"):
        social_oidc.verify_oidc_token("irrelevant", nonce="browser-nonce", provider_row=provider)


def test_staff_network_policy_read_failure_refuses_access(monkeypatch):
    from apps.makerspaces.models import Makerspace

    monkeypatch.setattr(Makerspace.objects, "filter", lambda **kwargs: [SimpleNamespace(pk=1)])
    monkeypatch.setattr(
        "apps.makerspaces.security_settings_person.space_value", Mock(side_effect=OperationalError("unavailable")),
    )
    with pytest.raises(PermissionDenied) as error:
        staff_network.assert_staff_network(SimpleNamespace(), SimpleNamespace(), {1})
    assert (error.value.status_code, error.value.detail["code"]) == (403, "staff_network_refused")


def test_verification_resend_throttle_uses_the_authenticated_mailbox():
    request = SimpleNamespace(user=SimpleNamespace(email="owner@example.test"),
                              data={"email": "different@example.test"})
    throttle = throttles.MemberVerificationEmailThrottle()
    resend = SimpleNamespace(throttle_scope="email_verification_resend")
    signup = SimpleNamespace(throttle_scope="member_sign_up")
    key = throttle.get_cache_key(request, resend)
    assert key != throttle.get_cache_key(request, signup)
    request.data = {}
    assert throttle.get_cache_key(request, resend) == key


@pytest.mark.django_db
def test_refresh_returns_authentication_refusal_if_account_disappears_between_reads(settings, monkeypatch):
    from tests.accounts.test_device_auth import attested_login

    user = User.objects.create_user("refresh-departure", password="strong-device-password")
    response, _ = attested_login(APIClient(), user, settings, monkeypatch)
    assert response.status_code == 200, response.data

    def disappear(*args):
        missing = SimpleNamespace(first=lambda: None, get=Mock(side_effect=User.DoesNotExist))
        monkeypatch.setattr(User.objects, "select_for_update",
                            lambda **kwargs: SimpleNamespace(filter=lambda **filters: missing, get=missing.get))

    monkeypatch.setattr(services_device_tokens, "assert_supported", disappear)
    result = APIClient().post(reverse("device-refresh"), {"refresh": response.data["refresh"]}, format="json")
    assert (result.status_code, result.data["code"]) == (401, "authentication_failed")


@pytest.mark.django_db
def test_restore_intent_cleanup_uses_the_bounded_deleter(monkeypatch):
    from apps.accounts import services_challenge_purge
    from apps.accounts.models_account_restore import AccountRestoreIntent

    delete = Mock(return_value=(0, {}))
    monkeypatch.setattr(services_challenge_purge.bounded, "delete", delete)
    services_challenge_purge.purge_spent_challenges()
    assert any(call.args[0].model is AccountRestoreIntent and call.args[1] == AccountRestoreIntent._meta.label
               for call in delete.call_args_list)


@pytest.mark.django_db
def test_legacy_logout_only_decodes_the_requested_session(monkeypatch):
    from apps.accounts import web_sessions
    from apps.accounts.tokens import SpaceWorksRefreshToken
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

    user = User.objects.create_user("legacy-session-lookup")
    first = SpaceWorksRefreshToken.for_user(user, web_session=False)
    untouched = SpaceWorksRefreshToken.for_user(user, web_session=False)
    decode = Mock(wraps=web_sessions.UntypedToken)
    monkeypatch.setattr(web_sessions, "UntypedToken", decode)

    assert web_sessions.revoke_legacy_session(user, first["jti"]).jti == first["jti"]
    decode.assert_called_once_with(str(first))
    assert not BlacklistedToken.objects.filter(token__jti=untouched["jti"]).exists()


@pytest.mark.django_db
def test_profile_photo_presign_response_is_private(monkeypatch):
    from apps.accounts import views_profile_photo
    from apps.constants import PRIVATE_NO_STORE

    user = User.objects.create_user("private-profile-presign")
    monkeypatch.setattr(views_profile_photo.photos, "presign", lambda *args: {"url": "https://example.test/upload"})
    client = APIClient()
    client.force_authenticate(user)
    response = client.post(reverse("member-profile-photo"), {"content_type": "image/png"}, format="json")
    assert response.status_code == 201, response.data
    assert response["Cache-Control"] == PRIVATE_NO_STORE


@pytest.mark.django_db
def test_legacy_password_reset_locks_credentials_before_changing_password(monkeypatch):
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode
    from apps.accounts import views_password

    user = User.objects.create_user("legacy-reset-locks", email="legacy@example.test", password="old-password")
    token = default_token_generator.make_token(user)
    lock = Mock(wraps=views_password.lock_credentials)
    monkeypatch.setattr(views_password, "lock_credentials", lock)
    response = APIClient().post(reverse("auth-reset-password"), {
        "uid": urlsafe_base64_encode(force_bytes(user.pk)), "token": token,
        "new_password": "Password-for-legacy-reset-065!",
    }, format="json")
    assert response.status_code == 200, response.data
    lock.assert_called_once_with(user, no_key=True)


def test_staff_role_notice_reads_each_scope_once(monkeypatch):
    from apps.accounts import staff_role_notices

    row = SimpleNamespace(
        status="active", receives_notifications=True, makerspace=object(),
        user=SimpleNamespace(account_kind="member", is_active=True, access_status="active", is_tenant_dump_stub=False),
    )
    envelope = SimpleNamespace(
        event=staff_role_notices.EVENT, revision="current",
        context={"roles": ["machine_manager"], "machine_type_ids": [3], "machine_ids": [7]},
    )
    type_scope = Mock(return_value=[3])
    machine_scope = Mock(return_value=[7])
    monkeypatch.setattr(staff_role_notices, "_row", lambda env: row)
    monkeypatch.setattr(staff_role_notices, "revision_for", lambda membership: "current")
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda space, **_more: True)
    monkeypatch.setattr("apps.accounts.staff_account_policy.role_keys", lambda membership: ["machine_manager"])
    monkeypatch.setattr("apps.machines.member_scope_services.current_scope", type_scope)
    monkeypatch.setattr("apps.machines.member_scope_services.current_machine_scope", machine_scope)
    assert staff_role_notices.eligible(envelope) is True
    type_scope.assert_called_once_with(row)
    machine_scope.assert_called_once_with(row)


@pytest.mark.django_db
def test_stale_signup_with_a_passkey_is_retained():
    from apps.accounts.models_webauthn import WebAuthnCredential

    user = User.objects.create_user("legacy-passkey", self_registered_at=timezone.now() - timedelta(days=2))
    WebAuthnCredential.objects.create(user=user, credential_id="legacy-passkey-credential",
                                      public_key=b"stored-key", rp_id="example.test")
    assert registration._self_registration_is_releasable(user, timezone.now()) is False


@pytest.mark.django_db
@pytest.mark.parametrize("changes", [{"is_active": False}, {"email": ""}])
def test_registration_resend_rechecks_the_current_account(changes, monkeypatch):
    user = User.objects.create_user("verification-stale", email="unverified@example.test")
    User.objects.filter(pk=user.pk).update(**changes)
    send = Mock()
    monkeypatch.setattr(services_registration, "send_email_verification_otp", send)
    assert services_registration.issue_challenge(user) is None
    assert not user.email_challenges.exists()
    send.assert_not_called()


@pytest.mark.django_db
def test_invitation_rechecks_the_redeemer_after_locking(monkeypatch):
    from apps.accounts import staff_invitation_acceptance

    user = User.objects.create_user("invite-stale", email="invitee@example.test")
    User.objects.filter(pk=user.pk).update(is_active=False)
    space = SimpleNamespace(pk=1)
    row = SimpleNamespace(email=user.email)
    monkeypatch.setattr(staff_invitation_acceptance, "lock_makerspace_rows",
                        create_autospec(staff_invitation_acceptance.lock_makerspace_rows, side_effect=lambda *args, **kwargs: SimpleNamespace(first=lambda: space)))
    monkeypatch.setattr(staff_invitation_acceptance, "_open", lambda *args, **kwargs: row)
    monkeypatch.setattr(staff_invitation_acceptance, "require_feature", Mock())
    monkeypatch.setattr(staff_invitation_acceptance, "require_module", Mock())

    with pytest.raises(PermissionDenied) as error:
        staff_invitation_acceptance._lock_redeemable(user, "checked-token", "space", space.pk)
    assert (error.value.status_code, error.value.detail.code) == (403, "permission_denied")


@pytest.mark.django_db
def test_native_registration_change_rolls_back_when_revocation_fails(monkeypatch):
    from apps.accounts import services_native_apps, views_platform_native_apps
    from apps.accounts.models_devices import NativeAppRegistration
    from apps.audit.models import AuditLog

    actor = User.objects.create_user("native-registry-editor")
    row = NativeAppRegistration.objects.create(
        status="approved", app_id="org.example.app", platform="apple", environment="production",
        signing_identities=["TEAMID1234"], verifier_config_key="test", approved_by=actor,
    )
    monkeypatch.setattr(services_native_apps, "revoke_registration", Mock(side_effect=RuntimeError("unavailable")))
    with pytest.raises(RuntimeError, match="unavailable"):
        views_platform_native_apps._save(SimpleNamespace(user=actor), row, {"status": "revoked"}, created=False)
    row.refresh_from_db()
    assert row.status == "approved"
    assert not AuditLog.objects.filter(action="native_app.registration_updated", target_id=str(row.pk)).exists()


@pytest.mark.django_db
def test_ip_rule_change_rolls_back_when_its_audit_fails(monkeypatch):
    from apps.accounts import views_platform_ip_access
    from apps.accounts.models import IPAccessRule

    actor = User.objects.create_user("ip-rule-editor")
    row = IPAccessRule.objects.create(cidr="203.0.113.0/24", action="allow", note="previous", created_by=actor)
    monkeypatch.setattr(views_platform_ip_access.audit, "record", Mock(side_effect=RuntimeError("unavailable")))
    request = SimpleNamespace(user=actor, data={"note": "changed"}, META={}, headers={})
    with pytest.raises(RuntimeError, match="unavailable"):
        views_platform_ip_access.IPAccessRuleDetailView().patch(request, row.pk)
    row.refresh_from_db()
    assert row.note == "previous"


def test_unavailable_event_does_not_import_event_authority(monkeypatch):
    from apps.accounts import services_event_grants

    monkeypatch.setattr(services_event_grants, "live_event", lambda event_id: None)
    monkeypatch.setitem(sys.modules, "apps.events.event_authority", None)
    assert services_event_grants.event_role_state(SimpleNamespace(), 1) == services_event_grants.LOST


def test_browser_github_link_ignores_the_sign_in_next_path(monkeypatch):
    from apps.accounts import views_social_link_browser

    start = Mock(return_value={"state": "test-state"})
    monkeypatch.setattr(views_social_link_browser, "start_github_link", start)
    request = SimpleNamespace(data={
        "redirect_uri": "https://app.example.test/callback", "nonce": "a" * 43, "next": "/member",
    })
    result = views_social_link_browser.GithubLinkStartView().post(request)

    assert result.status_code == 200
    assert result.data == {"state": "test-state"}
    start.assert_called_once_with(request, redirect_uri=request.data["redirect_uri"], nonce=request.data["nonce"])


@pytest.mark.django_db
def test_optional_media_failure_leaves_the_mailbox_alert_queued(monkeypatch):
    user = User.objects.create_user("alert-media-failure", email="owner@example.test")
    monkeypatch.setattr("apps.integrations.security_purpose.queue", Mock(side_effect=OperationalError("unavailable")))
    row = security_alerts.password_changed(user)

    row.refresh_from_db()
    assert row.user_id == user.pk
    assert row.delivery_state == "queued"
