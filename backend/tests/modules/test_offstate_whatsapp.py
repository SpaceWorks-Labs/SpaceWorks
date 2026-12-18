"""Switching off WhatsApp revokes its endpoint proof while retaining history."""

from base64 import urlsafe_b64encode
from uuid import uuid4

import pytest

from apps.integrations.models_contract import NotificationDelivery
from apps.integrations.notification_addressed import eligible
from apps.makerspaces.module_install import install_module
from apps.notifications.models_inbox import NotificationInboxRow
from tests.messaging.canonical_helpers import (
    OWN_SMS, envelope, platform_whatsapp, sms_channel, verified_endpoint, whatsapp_channel,
)
from tests.module_helpers import disable_module
from tests.return_helpers import make_member, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_whatsapp]


def test_whatsapp_off_blocks_the_same_verified_endpoint_without_disabling_other_modules(settings):
    settings.API_CLIENT_ENC_KEY = urlsafe_b64encode(b"w" * 32).decode()
    settings.MESSAGING_WEBHOOK_BASE_URL = "https://callbacks.example.test"
    settings.WHATSAPP_GRAPH_VERSION = "v23.0"
    space = make_space("mm2-whatsapp-eligibility")
    person = make_member("mm2-whatsapp-member", space, membership_role="member", role="requester")
    person.phone_e164 = "+14155552671"
    person.save(update_fields=["phone_e164"])
    platform_whatsapp()
    config = whatsapp_channel(space)
    sms = sms_channel(space, credentials=OWN_SMS)
    sms_generation = sms.generation
    inbox = NotificationInboxRow.objects.create(
        makerspace=space, user=person, feature="hardware_requests", event="accepted",
        event_key=uuid4(), audience=NotificationInboxRow.Audience.MEMBER, title="Request accepted",
    )
    endpoint = verified_endpoint(person, config)
    generation = endpoint.integration_generation
    intent = envelope(space, person, key="mm2-whatsapp")
    deliveries = NotificationDelivery.objects.filter(envelope=intent)
    original = set(space.enabled_modules)
    assert {"whatsapp", "sms", "notifications"} <= original
    assert eligible(intent, "whatsapp", endpoint) is True

    assert disable_module(space, "whatsapp") == ["whatsapp"]
    intent.refresh_from_db()
    assert set(intent.makerspace.enabled_modules) == original - {"whatsapp"}
    assert eligible(intent, "whatsapp", endpoint) is False
    assert not deliveries.exists()
    endpoint.refresh_from_db()
    revoked_at = endpoint.revoked_at
    assert revoked_at is not None
    assert (endpoint.verification_state, endpoint.configuration_id, endpoint.integration_generation) == (
        "revoked", config.pk, generation,
    )
    config.refresh_from_db()
    assert config.generation == generation + 1

    assert install_module(space, "whatsapp") == ["whatsapp"]
    intent.refresh_from_db()
    assert set(intent.makerspace.enabled_modules) == original
    assert eligible(intent, "whatsapp", endpoint) is False
    assert (endpoint.verification_state, endpoint.revoked_at) == ("revoked", revoked_at)
    assert not deliveries.exists()

    sms.refresh_from_db()
    assert (sms.generation, sms.enabled, sms.personal_enabled) == (sms_generation, True, True)
    inbox.refresh_from_db()
    assert (inbox.title, inbox.read_at, inbox.archived_on) == ("Request accepted", None, None)

    config.refresh_from_db()
    fresh_endpoint = verified_endpoint(person, config)
    fresh_intent = envelope(space, person, key="mm2-whatsapp-reverified")
    assert fresh_endpoint.pk != endpoint.pk
    assert eligible(fresh_intent, "whatsapp", fresh_endpoint) is True
