"""FLOW-MEMBER (decision 1139): the member's messaging consent in each state, with the exact refusals.

Consent is append-only (one row per decision); opt-in needs a verified phone and a configured sender; WhatsApp
opt-in needs its signed endpoint proof; opt-out is always allowed; a non-member and an anonymous caller are refused.
"""
import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.integrations.models_messaging_consent import MessagingConsent
from tests.messaging.canonical_helpers import platform_sms, sms_channel

pytestmark = pytest.mark.django_db


def _post(client, space, **body):
    return client.post(reverse("member-messaging-consent"),
                       {"makerspace": space.pk, "channel": "sms", "action": "opted_in", **body}, format="json")


def _consented(client, space):
    return client.get(reverse("member-messaging"), {"makerspace": space.pk}).data["sms"]["consented"]


def test_opt_in_then_out_then_in_appends_a_row_each_time_and_the_state_follows_the_last(client, space, member):
    platform_sms()
    sms_channel(space)
    client.force_authenticate(member)
    assert _post(client, space).status_code == 200 and _consented(client, space) is True
    assert _post(client, space, action="opted_out").status_code == 200 and _consented(client, space) is False
    assert _post(client, space).status_code == 200 and _consented(client, space) is True
    rows = list(MessagingConsent.objects.filter(user=member, channel="sms").order_by("pk").values_list("action", flat=True))
    assert rows == ["opted_in", "opted_out", "opted_in"]


def test_opt_in_without_a_verified_phone_is_409_phone_unverified_but_opt_out_is_allowed(client, space, member):
    platform_sms()
    sms_channel(space)
    User.objects.filter(pk=member.pk).update(phone_verified_at=None)
    client.force_authenticate(User.objects.get(pk=member.pk))
    refused = _post(client, space)
    assert refused.status_code == 409 and str(refused.data["code"]) == "phone_unverified"
    assert not MessagingConsent.objects.filter(user=member).exists()
    assert _post(client, space, action="opted_out").status_code == 200


def test_opt_in_with_no_sender_configured_is_a_typed_400_and_writes_nothing(client, space, member):
    client.force_authenticate(member)
    refused = _post(client, space)
    assert refused.status_code == 400 and "channel" in refused.data
    assert not MessagingConsent.objects.filter(user=member).exists()


def test_invalid_action_and_channel_are_400_and_whatsapp_opt_in_needs_its_endpoint_proof(client, space, member):
    platform_sms()
    sms_channel(space)
    client.force_authenticate(member)
    assert _post(client, space, action="maybe").status_code == 400
    assert _post(client, space, channel="telegram").status_code == 400
    whatsapp = _post(client, space, channel="whatsapp")
    assert whatsapp.status_code == 400 and "channel" in whatsapp.data
    assert not MessagingConsent.objects.filter(user=member).exists()


def test_anonymous_is_401_and_a_non_member_is_404_and_writes_nothing(client, space, member):
    platform_sms()
    sms_channel(space)
    assert _post(client, space).status_code == 401
    outsider = User.objects.create_user(username="fm-consent-outsider", phone_e164="+14155552672")
    client.force_authenticate(outsider)
    assert _post(client, space).status_code == 404
    assert not MessagingConsent.objects.exists()
