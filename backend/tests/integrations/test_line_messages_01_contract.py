
"""Consent, attribution and schema checks for the messaging findings."""
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest
from django.db.models.query import QuerySet
from django.test import override_settings
from django.urls import include, path
from django.utils.translation import override
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.audit.models import AuditLog
from apps.integrations.messaging import projections, worker
from apps.integrations.messaging.consent import member_payload
from apps.integrations.messaging.protections import recipient_hash, suppressed
from apps.integrations.messaging.resolver import resolve_sender
from apps.integrations.messaging.stops import append_stop_consents, process_stop
from apps.integrations.messaging.transport import SendResult
from apps.integrations.messaging.views_test import MessagingTestView
from apps.integrations.models import MessagingConsent, MessagingDelivery
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.models_cutover import NotificationIngress
from apps.integrations.models_endpoints import ChannelConfiguration
from apps.integrations.notification_api_channels import ChannelSettingsView
from apps.integrations.notification_api_delivery import ContractTestView
from apps.integrations.notification_privacy import scrub_account
from apps.integrations.notification_sender import canonical_sender
from apps.tenant_migration.gate_runtime import tenant_write
from tests.integrations.reconciliation_helpers import account, sms_config
from tests.l3_local.helpers import card_space
from tests.messaging.canonical_helpers import channel_manager, envelope, verified_endpoint
from tests.return_helpers import make_space


@pytest.mark.django_db
def test_verified_whatsapp_contact_needs_consent_from_current_generation():
    space = make_space("messages-live-consent")
    user = account()
    config = ChannelConfiguration.objects.create(makerspace=space, channel="whatsapp", provider="meta",
        enabled=True, personal_enabled=True, generation=2, integration_identity="identity", sender_key="sender")
    endpoint = verified_endpoint(user, config, destination="+14155550121")
    without_consent = member_payload(space, user)["whatsapp"]
    assert (without_consent["phone_verified"], without_consent["consented"]) == (True, False)
    with tenant_write(space.pk):
        consent = {"makerspace": space, "user": user, "channel": "whatsapp", "action": "opted_in",
                   "source": "member_settings", "sender_key": config.sender_key, "endpoint": endpoint}
        MessagingConsent.objects.create(**consent, configuration_generation=1)
        assert member_payload(space, user)["whatsapp"]["consented"] is False
        MessagingConsent.objects.create(**consent, configuration_generation=config.generation)
    assert member_payload(space, user)["whatsapp"]["consented"] is True


@pytest.mark.django_db
def test_stop_annotation_visits_only_owners_of_the_matching_sender(monkeypatch):
    same_sender, other_sender = make_space("messages-stop-a"), make_space("messages-stop-b")
    user = account()
    for space, sender in [(same_sender, "sender-a"), (other_sender, "sender-b")]:
        with tenant_write(space.pk):
            MessagingConsent.objects.create(makerspace=space, user=user, channel="sms",
                action="opted_in", source="member_settings", sender_key=sender)
    event = SimpleNamespace(channel="sms", sender_key="sender-a", payload={
        "stop": True, "phone_hash": recipient_hash("phone", "+14155550121"),
    })
    annotate = Mock()
    monkeypatch.setattr("apps.integrations.messaging.stops._append_stop_consent", annotate)
    append_stop_consents(event)
    annotate.assert_called_once_with(event, same_sender.pk, user.pk, event.payload["phone_hash"])


@pytest.mark.django_db
def test_stop_survives_django_secret_rotation_when_legacy_key_is_pinned(monkeypatch, settings):
    settings.MESSAGING_RECIPIENT_HASH_KEY = ""  # read from settings since line-messages-01-r2
    settings.SECRET_KEY_FALLBACKS = []
    settings.SECRET_KEY = "old-django-key"
    phone = "+14155550121"
    event = SimpleNamespace(channel="sms", sender_key="original-sender",
                            payload={"stop": True, "phone_hash": recipient_hash("phone", phone)})
    process_stop(event)

    settings.MESSAGING_RECIPIENT_HASH_KEY = settings.SECRET_KEY
    settings.SECRET_KEY = "replacement-django-key"
    assert suppressed("sms", "original-sender", recipient_hash("phone", phone))


@pytest.mark.django_db
def test_resolver_delegates_to_canonical_tenant_sender_and_refuses_unreadable_own_config(monkeypatch):
    space = make_space("messages-own-sender")
    sms_config(space)
    expected = canonical_sender(space, "sms")
    assert expected is not None
    assert resolve_sender(space, "sms") == expected
    unreadable = Mock(side_effect=ValueError("unreadable"))
    monkeypatch.setattr(ChannelConfiguration, "get_credentials", unreadable)
    assert resolve_sender(space, "sms") is None
    unreadable.assert_called()


def test_generic_sms_message_and_family_label_go_through_translation(monkeypatch):
    translations = {
        projections.SMS_UPDATE: "{makerspace.name}: Es gibt Neuigkeiten zu {feature}.",
        "Hardware requests": "Ausleihen",
    }
    monkeypatch.setattr(projections, "gettext", lambda text: translations.get(text, text))
    with override("de"):
        assert projections.render_sms("hardware_requests", "submitted", "member", {"makerspace.name": "Werkstatt"}) == (
            "Werkstatt: Es gibt Neuigkeiten zu Ausleihen."
        )


@pytest.mark.django_db
def test_legacy_completion_cannot_rearm_an_uncertain_send():
    space, user = make_space("messages-legacy-completion"), account()
    with tenant_write(space.pk):
        row = MessagingDelivery.objects.create(makerspace=space, user=user, channel="sms",
            audience="member", feature="hardware_requests", event="accepted", event_key="ambiguous")
        token = worker.claim(row.pk)
    sender = SimpleNamespace(channel="sms", provider="twilio")
    assert worker.complete(row.pk, token, sender, SendResult(error_code="timeout", retryable=True, ambiguous=True))
    row.refresh_from_db()
    assert (row.status, row.error_code, row.lease_token) == ("failed", "timeout", None)


@pytest.mark.django_db
@pytest.mark.parametrize("change", [
    {"credentials": {}}, {"provider": "twilio"}, {"integration_identity": "new-identity"}, {"use_platform_sender": True},
])
def test_sender_rotations_require_recent_reauthentication(change, monkeypatch):
    space = make_space("messages-reauth")
    actor = channel_manager(space)
    config = sms_config(space)
    monkeypatch.setattr("apps.accounts.reauthentication.current", lambda request: None)
    request = APIRequestFactory().patch("/", change, format="json")
    force_authenticate(request, actor)
    response = ChannelSettingsView.as_view()(request, makerspace_id=space.pk, channel="sms")
    assert (response.status_code, response.data["code"]) == (403, "recent_reauth_required")
    config.refresh_from_db()
    assert config.generation == 2


@pytest.mark.django_db
def test_addressed_channel_diagnostic_audit_records_its_actor(monkeypatch):
    space = make_space("messages-test-actor")
    actor = channel_manager(space)
    intent = envelope(space, actor, key="audit-addressed-test")
    monkeypatch.setattr("apps.integrations.notification_diagnostics.queue", lambda *args, **kwargs: (None, intent))
    request = APIRequestFactory().post("/", {"channel": "sms"}, format="json")
    force_authenticate(request, actor)
    response = ContractTestView.as_view()(request, makerspace_id=space.pk)
    assert (response.status_code, response.data["accepted"], response.data["error_code"]) == (200, False, "not_configured")
    audit = AuditLog.objects.get(makerspace=space, action="notification.channel_tested")
    assert (audit.actor_id, audit.meta) == (actor.pk, {"channel": "sms", "accepted": False})


@pytest.mark.django_db
def test_failed_legacy_diagnostic_audit_rolls_back_the_envelope(monkeypatch):
    space = card_space("messages-test-atomic", modules=("sms",))
    actor = channel_manager(space)
    monkeypatch.setattr("apps.integrations.notification_delivery.ensure_deliveries", lambda row: None)
    monkeypatch.setattr("apps.integrations.messaging.views_test.record", Mock(side_effect=RuntimeError("audit unavailable")))
    request = APIRequestFactory().post("/", {"channel": "sms"}, format="json")
    force_authenticate(request, actor)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        MessagingTestView.as_view()(request, makerspace_id=space.pk)
    assert not NotificationEnvelope.objects.filter(makerspace=space, source_kind="notification.test").exists()


@pytest.mark.django_db
def test_account_scrub_streams_ingress_and_clears_account_bound_proof(monkeypatch):
    space, user = make_space("messages-scrub"), account()
    receipt = NotificationIngress(makerspace=space, makerspace_reference=space.pk, signed_user=user,
        channel="whatsapp", provider="meta", transport="legacy", sender_key="sender", dedupe_key="a" * 64)
    receipt.set_payload({"proof_code": "link-proof", "proof_user_id": user.pk, "destination": "+14155550121"})
    streamed = []
    original = QuerySet.iterator

    def iterator(self, *, chunk_size=None):
        if self.model is NotificationIngress:
            streamed.append((self, chunk_size))
        return original(self, chunk_size=chunk_size)

    monkeypatch.setattr(QuerySet, "iterator", iterator)
    with tenant_write(space.pk):
        receipt.save()
        scrub_account(user, space.pk)
    [(queryset, chunk_size)] = streamed
    assert chunk_size == 200 and queryset._result_cache is None
    receipt.refresh_from_db()
    assert receipt.signed_user_id is None
    assert receipt.get_payload() == {"proof_code": "", "proof_user_id": None, "destination": ""}


REVIEWED_OPERATIONS = [
    "DELETE /api/v1/integrations/makerspace/{makerspace_id}/personal/endpoints/{id}",
    "GET /api/v1/admin/makerspace/{makerspace_id}/messaging-settings",
    "GET /api/v1/admin/makerspace/{makerspace_id}/reminder-messaging",
    "GET /api/v1/admin/makerspace/{makerspace_id}/whatsapp-templates",
    "GET /api/v1/admin/makerspace/{makerspace_id}/whatsapp-templates/catalog",
    "GET /api/v1/integrations/makerspace/{makerspace_id}/channels",
    "GET /api/v1/integrations/makerspace/{makerspace_id}/channels/{channel}",
    "GET /api/v1/integrations/makerspace/{makerspace_id}/discord/oauth/callback",
    "GET /api/v1/integrations/makerspace/{makerspace_id}/mattermost/oauth/callback",
    "GET /api/v1/integrations/makerspace/{makerspace_id}/personal/deliveries",
    "GET /api/v1/integrations/makerspace/{makerspace_id}/personal/endpoints",
    "GET /api/v1/integrations/makerspace/{makerspace_id}/personal/preferences",
    "GET /api/v1/integrations/makerspace/{makerspace_id}/slack/oauth/callback",
    "GET /api/v1/integrations/messaging/whatsapp/m/{makerspace_id}",
    "GET /api/v1/integrations/messaging/whatsapp/platform",
    "GET /api/v1/me/messaging",
    "PATCH /api/v1/admin/makerspace/{makerspace_id}/messaging-settings",
    "PATCH /api/v1/admin/makerspace/{makerspace_id}/reminder-messaging",
    "PATCH /api/v1/integrations/makerspace/{makerspace_id}/channels/{channel}",
    "POST /api/v1/admin/makerspace/{makerspace_id}/messaging-settings/test",
    "POST /api/v1/admin/makerspace/{makerspace_id}/reminder-messaging/preview",
    "POST /api/v1/admin/makerspace/{makerspace_id}/whatsapp-templates",
    "POST /api/v1/integrations/makerspace/{makerspace_id}/channels-test",
    "POST /api/v1/integrations/makerspace/{makerspace_id}/discord/inbound",
    "POST /api/v1/integrations/makerspace/{makerspace_id}/discord/installation",
    "POST /api/v1/integrations/makerspace/{makerspace_id}/discord/oauth/callback",
    "POST /api/v1/integrations/makerspace/{makerspace_id}/mattermost/inbound",
    "POST /api/v1/integrations/makerspace/{makerspace_id}/mattermost/installation",
    "POST /api/v1/integrations/makerspace/{makerspace_id}/mattermost/oauth/callback",
    "POST /api/v1/integrations/makerspace/{makerspace_id}/personal/challenges/{challenge_id}/verify",
    "POST /api/v1/integrations/makerspace/{makerspace_id}/personal/endpoints/start",
    "POST /api/v1/integrations/makerspace/{makerspace_id}/slack/inbound",
    "POST /api/v1/integrations/makerspace/{makerspace_id}/slack/install/start",
    "POST /api/v1/integrations/makerspace/{makerspace_id}/slack/oauth/callback",
    "POST /api/v1/integrations/messaging/twilio/m/{makerspace_id}/inbound",
    "POST /api/v1/integrations/messaging/twilio/m/{makerspace_id}/status",
    "POST /api/v1/integrations/messaging/twilio/platform/inbound",
    "POST /api/v1/integrations/messaging/twilio/platform/status",
    "POST /api/v1/integrations/messaging/whatsapp/m/{makerspace_id}",
    "POST /api/v1/integrations/messaging/whatsapp/platform",
    "POST /api/v1/me/messaging/consent",
    "PUT /api/v1/integrations/makerspace/{makerspace_id}/personal/preferences",
]


def test_reviewed_messaging_operations_have_titles_and_legacy_write_has_no_success():
    from apps.integrations.messaging.urls import member_urlpatterns, staff_urlpatterns

    patterns = [path("api/v1/", include(member_urlpatterns)), path("api/v1/admin/", include(staff_urlpatterns))]
    for module in ("notification_contract_urls", "notification_slack_urls", "notification_discord_urls",
                   "notification_mattermost_urls"):
        patterns.append(path("api/v1/integrations/", include(f"apps.integrations.{module}")))
    # line-messages-01-r2 R2-F4: the Twilio/WhatsApp webhooks are reviewed too.
    patterns.append(path("api/v1/integrations/messaging/", include("apps.integrations.messaging.urls_webhooks")))
    urlconf = ModuleType("line_messages_schema")
    urlconf.urlpatterns = patterns
    with override_settings(ROOT_URLCONF=urlconf):
        paths = SchemaGenerator(patterns=patterns).get_schema(public=True)["paths"]

    reviewed = []
    for route, methods in paths.items():
        for method, operation in methods.items():
            reviewed.append(f"{method.upper()} {route}")
            assert operation.get("summary"), operation["operationId"]
    # A new messaging route fails here by name until someone has reviewed it and listed it.
    assert sorted(reviewed) == REVIEWED_OPERATIONS

    post = paths["/api/v1/admin/makerspace/{makerspace_id}/whatsapp-templates"]["post"]
    assert {"410", "503"} <= set(post["responses"])
    assert not any(code.startswith("2") for code in post["responses"])
