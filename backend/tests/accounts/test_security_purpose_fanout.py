"""605(a): only proven security receipts bypass optional choices and quiet hours."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.db import transaction
from django.utils import timezone

from apps.accounts.authority_notices import record
from apps.accounts.models import User
from apps.integrations import security_purpose as policy
from apps.integrations.models import EmailLog, PushDevice
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.models_endpoints import ChannelConfiguration, NotificationEndpoint
from apps.integrations.models_messaging_consent import MessagingConsent
from apps.integrations.models_timing import NotificationTimingPolicy
from apps.integrations.notification_outbox import ready
from apps.integrations.notification_resolution import resolve
from apps.notifications.models_preferences import NotificationPreference
from tests.accounts.account_factories import device_grant
from tests.return_helpers import make_space
from tests.tenant_rls.conftest import probe  # noqa: F401 -- real bound-role enforcement

pytestmark = pytest.mark.django_db


@pytest.fixture
def security_world(settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = False
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *args: None)
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *args: None)
    monkeypatch.setattr("apps.integrations.push.push_configured", lambda: True)
    space = make_space("security-media")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"sms", "whatsapp", "mobile", "member_accounts", "notifications"})
    space.enabled_features = sorted(set(space.enabled_features) | {"mobile.push", "notifications.quiet_hours"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    now = timezone.now()
    user = User.objects.create_user("security-medium-owner", email="owner@example.test", email_verified_at=now,
                                   phone_e164="+14155550120", phone_verified_at=now)
    configs = {}
    for channel, provider, key in [("sms", "twilio", "sms-sender"), ("whatsapp", "meta", "wa-sender")]:
        config = ChannelConfiguration.objects.create(makerspace=space, channel=channel, provider=provider,
            enabled=True, personal_enabled=True, integration_identity=key, sender_key=key, use_platform_sender=False)
        configs[channel] = config
    sender = SimpleNamespace(sender_key="sms-sender", provider="twilio", provider_source="own")
    monkeypatch.setattr("apps.integrations.notification_sender.sms_sender", lambda config: sender if config else None)
    monkeypatch.setattr("apps.integrations.messaging.resolver.resolve_sender", lambda space, channel: SimpleNamespace(
        sender_key=configs[channel].sender_key, provider=configs[channel].provider))
    consent = MessagingConsent.objects.create(makerspace=space, user=user, channel="sms", action="opted_in",
        source="member_settings", phone_e164=user.phone_e164, phone_verified_at=now,
        sender_key="sms-sender", configuration_generation=configs["sms"].generation)
    endpoint = NotificationEndpoint.objects.create(makerspace=space, user=user, channel="whatsapp", provider="meta",
        destination="+14155550120", provider_subject="proof-subject", identity_digest="a" * 64,
        configuration=configs["whatsapp"], integration_identity="wa-sender", integration_generation=1,
        verified_at=now, consented_at=now, consent_version="2026-11-16")
    grant = device_grant(user)
    device = PushDevice.objects.create(user=user, makerspace=space, device_grant=grant, provider="fcm",
        environment=grant.environment, token_fingerprint="b" * 64, token_ciphertext="test-token")
    NotificationPreference.objects.create(makerspace=space, user=user, category="api_access", channels=[],
        email_fallback=False, event_overrides={"staff_role_revoked": False})
    NotificationTimingPolicy.objects.create(makerspace=space, channels=["sms", "whatsapp", "native_push"])
    return SimpleNamespace(space=space, user=user, endpoint=endpoint, configs=configs, consent=consent,
                           device=device, grant=grant)


def medium(world, event="staff_role_revoked"):
    receipt = record(None, world.user, event, makerspace=world.space)
    envelope = NotificationEnvelope.objects.get(source_kind=policy.AUTHORITY_SOURCE, source_id=str(receipt.pk))
    return receipt, envelope


def test_mandatory_loss_reaches_every_verified_medium_despite_optout_and_quiet(security_world, monkeypatch):
    w = security_world
    w.user.access_status = "restricted"
    w.user.save(update_fields=["access_status"])
    receipt, envelope = medium(w)
    assert list(EmailLog.objects.filter(source_kind="accounts.authority_change", source_id=str(receipt.pk))
                .values_list("recipient_id", "connection_kind", "makerspace_id")) == [(w.user.pk, "platform", None)]
    assert [target.channel for target in resolve(envelope)] == ["sms", "whatsapp", "native_push"]
    monkeypatch.setattr("apps.integrations.quiet_hours.quiet_until", lambda *a: timezone.now() + timedelta(hours=8))
    assert ready(envelope) is False  # the mailbox's first attempt has priority across worker races
    EmailLog.objects.filter(source_kind="accounts.authority_change", source_id=str(receipt.pk)).update(status="failed", attempts=1)
    assert ready(envelope) is True
    assert envelope.mandatory is True
    assert policy.render(envelope).keys() == {"subject", "text"}
    assert "proof-subject" not in str(policy.render(envelope))


@pytest.mark.parametrize("limit,expected", [
    ("sms_consent", ["whatsapp", "native_push"]), ("wa_consent", ["sms", "native_push"]),
    ("sms_suppression", ["whatsapp", "native_push"]), ("wa_suppression", ["sms", "native_push"]),
    ("phone_proof", ["whatsapp", "native_push"]), ("endpoint_proof", ["sms", "native_push"]),
    ("push_grant", ["sms", "whatsapp"]), ("sender_rotation", ["whatsapp", "native_push"]),
    ("module", ["whatsapp", "native_push"]),
])
def test_security_transport_keeps_revocation_suppression_and_module_limits(security_world, monkeypatch, limit, expected):
    w = security_world
    _, envelope = medium(w)
    if limit in {"sms_consent", "wa_consent"}:
        MessagingConsent.objects.create(makerspace=w.space, user=w.user, channel="sms" if limit == "sms_consent" else "whatsapp",
            action="opted_out", source="member_settings")
    elif limit.endswith("suppression"):
        from apps.integrations.messaging.stops import suppress_recipient
        from apps.integrations.messaging.protections import recipient_hash
        channel = "sms" if limit == "sms_suppression" else "whatsapp"
        suppress_recipient(channel, w.configs[channel].sender_key, recipient_hash("phone", w.user.phone_e164), reason="provider_opt_out")
    elif limit == "phone_proof":
        User.objects.filter(pk=w.user.pk).update(phone_verified_at=None)
    elif limit == "endpoint_proof":
        NotificationEndpoint.objects.filter(pk=w.endpoint.pk).update(revoked_at=timezone.now(), verification_state="revoked")
    elif limit == "push_grant":
        type(w.grant).objects.filter(pk=w.grant.pk).update(status="revoked", revoked_at=timezone.now())
    elif limit == "sender_rotation":
        ChannelConfiguration.objects.filter(pk=w.configs["sms"].pk).update(generation=2)
    else:
        w.space.enabled_modules.remove("sms")
        w.space.save(update_fields=["enabled_modules"])
    assert [target.channel for target in resolve(envelope)] == expected


def test_a_changed_address_goes_by_sms_and_chat_and_an_undo_by_neither(security_world):
    """Signing out everywhere switches push off first; an undo also ends chats and unlinks the phone."""
    from apps.accounts import security_alerts
    from apps.accounts.credential_revocation import revoke_all_credentials, revoke_sessions_only
    from apps.accounts.security_not_me_methods import remove_added_methods

    w = security_world

    def envelope(alert):
        return NotificationEnvelope.objects.get(source_kind=policy.ALERT_SOURCE, source_id=str(alert.pk))

    revoke_sessions_only(w.user, reason="account.email_changed", actor=w.user)
    alert = security_alerts.email_changed(w.user, w.user.email)
    assert [target.channel for target in resolve(envelope(alert))] == ["sms", "whatsapp"]
    revoke_all_credentials(w.user, reason="account.not_me", actor=w.user)
    moved = security_alerts.email_moved(w.user)
    remove_added_methods(User.objects.get(pk=w.user.pk), alert, undo=alert)
    assert resolve(envelope(moved)) == []


def test_no_forged_or_historical_receipt_or_reconnected_device_can_acquire_security_work(security_world):
    w = security_world
    _, envelope = medium(w)
    envelope.revision = "forged"
    envelope.save(update_fields=["revision"])
    assert resolve(envelope) == []
    envelope.source_kind = "migration.history"
    envelope.save(update_fields=["source_kind"])
    assert policy.designated(envelope) is False
    assert resolve(envelope) == []
    _, fresh = medium(w)
    second = PushDevice.objects.create(user=w.user, makerspace=w.space, device_grant=w.grant, provider="fcm",
        environment=w.grant.environment, token_fingerprint="c" * 64, token_ciphertext="new-token")
    assert policy.device_allowed(second, fresh) is False
    assert policy.device_allowed(w.device, fresh) is True


def test_receipt_and_all_media_roll_back_and_replay_deduplicates(security_world):
    w = security_world
    before = NotificationEnvelope.objects.count()
    with pytest.raises(RuntimeError), transaction.atomic():
        medium(w)
        raise RuntimeError("rollback")
    assert NotificationEnvelope.objects.count() == before
    receipt, envelope = medium(w)
    policy.queue(w.user, receipt, event="staff_role_revoked")
    assert NotificationEnvelope.objects.filter(source_kind=policy.AUTHORITY_SOURCE, source_id=str(receipt.pk)).count() == 1
    assert envelope.recipient_id == w.user.pk


@pytest.mark.parametrize("kind", ["new_device", "password_changed", "mfa_changed"])
def test_each_605a_login_credential_and_recovery_fact_uses_the_same_policy(security_world, kind):
    from apps.accounts.security_alerts import create
    w = security_world
    alert = create(w.user, kind)
    envelope = NotificationEnvelope.objects.get(source_kind=policy.ALERT_SOURCE, source_id=str(alert.pk))
    assert [target.channel for target in resolve(envelope)] == ["sms", "whatsapp", "native_push"]
    assert ready(envelope) is False
    type(alert).objects.filter(pk=alert.pk).update(delivery_attempts=1, delivery_state="held")
    assert ready(envelope) is True  # an unknown mailbox result must not disable other proven media


def test_other_verified_media_survive_missing_mailbox_and_optional_source_has_no_exception(security_world):
    from apps.accounts.security_alerts import create
    w = security_world
    w.user.email_verified_at = None
    w.user.save(update_fields=["email_verified_at"])
    alert = create(w.user, "password_changed")
    envelope = NotificationEnvelope.objects.get(source_kind=policy.ALERT_SOURCE, source_id=str(alert.pk))
    assert ready(envelope) is True
    assert [target.channel for target in resolve(envelope)] == ["sms", "whatsapp", "native_push"]
    envelope.source_kind = "accounts.staff_role"
    envelope.save(update_fields=["source_kind"])
    assert policy.designated(envelope) is False
    assert resolve(envelope) == []


@pytest.mark.parametrize("provider_name", ["meta", "twilio"])
def test_provider_send_boundary_keeps_security_exception_and_rechecks_receipt(security_world, monkeypatch, provider_name):
    w = security_world
    config = w.configs["whatsapp"]
    if provider_name == "twilio":
        config.provider = "twilio"
        config.save(update_fields=["provider"])
        w.endpoint.provider = "twilio"
        w.endpoint.save(update_fields=["provider"])
    w.user.access_status = "restricted"
    w.user.save(update_fields=["access_status"])
    _, envelope = medium(w)
    if provider_name == "meta":
        from apps.integrations.notification_wa_meta import MetaWhatsAppProvider
        adapter = MetaWhatsAppProvider(config)
        adapter._delivery = SimpleNamespace(envelope=envelope)
        monkeypatch.setattr(adapter, "_ready", lambda: True)
        allowed = lambda: adapter._live_target(w.endpoint)
    else:
        from apps.integrations.notification_wa_twilio import TwilioWhatsAppProvider
        adapter = TwilioWhatsAppProvider(config)
        allowed = lambda: adapter.valid_endpoint(w.endpoint, envelope)
    assert allowed() is True
    envelope.revision = "forged"
    envelope.save(update_fields=["revision"])
    assert allowed() is False
    assert policy.owner_allowed(w.space, w.user.pk) is False


@pytest.mark.parametrize("body", [policy.BODY, "Tenant edited wording", "Review {{1}}"])
def test_security_provider_template_approval_proves_fixed_platform_wording(body):
    from apps.integrations.notification_wa_meta_templates import document_header_approved, template_content
    from apps.integrations.notification_wa_twilio_templates import approved_text_content
    binding = SimpleNamespace(event="staff_role_revoked", audience="member", feature="api_access", locale="en",
        variables=[], approved=True, needs_review=False, template_name="security_notice", validation_schema={})
    accepted = body == policy.BODY
    assert document_header_approved(binding, {"components": [{"type": "BODY", "text": body}]}) is accepted
    binding.template_name = "HX" + "a" * 32
    content = {"account_sid": "AC" + "b" * 32, "sid": binding.template_name, "language": "en",
               "types": {"twilio/text": {"body": body}}, "variables": {}}
    assert approved_text_content(SimpleNamespace(account_sid=content["account_sid"]), binding, content) is accepted
    binding.template_name = "security_notice"
    assert template_content(binding, {}) is None  # legacy approval lacks the fixed-body proof
    binding.validation_schema = {"body": [], "security_body": body}
    assert (template_content(binding, {}) is not None) is accepted


def test_platform_admin_creation_is_optional_and_old_grant_cannot_replay(security_world):
    from apps.accounts.authority_notices import prepare_platform_gain
    admin = User.objects.create_superuser("notice-platform-admin", email="admin@example.test", password="platform-pass",
                                         email_verified_at=timezone.now())
    log = EmailLog.objects.get(source_kind="accounts.platform_authority", recipient=admin)
    assert log.event == "platform_authority_granted"
    assert prepare_platform_gain(log) is True
    admin.optional_notice_events = {"accounts.platform_authority_granted": False}
    admin.save(update_fields=["optional_notice_events"])
    assert prepare_platform_gain(log) is False
    admin.is_active = False
    admin.save(update_fields=["is_active"])
    assert prepare_platform_gain(log) is False
    assert EmailLog.objects.filter(source_kind="accounts.authority_change", recipient=admin,
                                   event="access_restricted").count() == 1


def test_tenant_bound_loss_fans_out_only_to_owners_existing_media_across_spaces(security_world, probe):
    from apps.tenant_rls.context import tenant_context, current
    w = security_world
    other = make_space("security-medium-second-space")
    other.enabled_modules = list(w.space.enabled_modules)
    other.enabled_features = list(w.space.enabled_features)
    other.save(update_fields=["enabled_modules", "enabled_features"])
    PushDevice.objects.create(user=w.user, makerspace=other, device_grant=w.grant, provider="fcm",
        environment=w.grant.environment, token_fingerprint="d" * 64, token_ciphertext="second-space-token")
    stranger = User.objects.create_user("unrelated-security-medium")
    stranger_grant = device_grant(stranger)
    PushDevice.objects.create(user=stranger, makerspace=other, device_grant=stranger_grant, provider="fcm",
        environment=stranger_grant.environment, token_fingerprint="e" * 64, token_ciphertext="unrelated-token")
    with tenant_context(w.space.pk):
        receipt = record(None, w.user, "staff_role_revoked", makerspace=w.space)
        assert current().scope == frozenset({w.space.pk})
    envelopes = NotificationEnvelope.objects.filter(source_kind=policy.AUTHORITY_SOURCE, source_id=str(receipt.pk))
    assert set(envelopes.values_list("makerspace_id", "recipient_id")) == {(w.space.pk, w.user.pk), (other.pk, w.user.pk)}
    assert [target.channel for target in resolve(envelopes.get(makerspace=other))] == ["native_push"]
