"""FEAT-MESSAGING: single-message reminder routing, the three nudges, and per-space wording."""
from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.models import ReminderRoutingSettings, ReminderWording
from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
from apps.integrations.notification_resolution import DeliveryTarget
from apps.integrations.reminder_kinds import KIND_KEYS
from apps.integrations.reminder_routing import choose, exhausted, is_single_route
from apps.integrations.reminder_wording import render_text, validate_text
from rest_framework.exceptions import ValidationError

pytestmark = pytest.mark.django_db


def settings_url(space):
    return reverse("reminder-messaging", kwargs={"makerspace_id": space.pk})


def preview_url(space):
    return reverse("reminder-messaging-preview", kwargs={"makerspace_id": space.pk})


# ---- wording: validation and safe rendering ------------------------------------------------

@pytest.mark.parametrize("text", ["Hi {{ first_name }}", "{user.password}", "{unknown}", "{first_name", "a } b",
                                  "{first_name.__class__}", "{0}"])
def test_wording_rejects_anything_but_allow_listed_placeholders(text):
    with pytest.raises(ValidationError):
        validate_text(text, "short_text")


def test_wording_accepts_the_allow_list_and_plain_text():
    validate_text("Hi {first_name}, {space_name} {plan} {due_date} {amount} {link}", "email_body")
    validate_text("No placeholders at all.", "short_text")


def test_subject_must_be_one_line():
    with pytest.raises(ValidationError):
        validate_text("Line one\nBcc: x@example.org", "email_subject")


def test_values_are_substituted_once_and_stripped_of_control_characters():
    out = render_text("Hi {first_name} at {space_name}", {"first_name": "{space_name}\r\nBcc: x", "space_name": "Lab"})
    assert out == "Hi {space_name} Bcc: x at Lab"  # the value was NOT re-expanded; CR/LF became one space


# ---- settings API -----------------------------------------------------------------------------

def test_settings_default_payload_lists_every_kind_and_the_whatsapp_note(space, manager, client):
    client.force_authenticate(manager)
    response = client.get(settings_url(space))
    assert response.status_code == 200
    assert [k["key"] for k in response.data["kinds"]] == list(KIND_KEYS)
    assert all(k["custom"] is None and k["defaults"]["short_text"] for k in response.data["kinds"])
    assert response.data["routing"]["grace_ending_enabled"] is True
    assert "approved" in response.data["whatsapp_note"]


def test_patch_saves_routing_and_wording_and_audits_field_names_only(space, manager, client):
    client.force_authenticate(manager)
    body = {"routing": {"fallback_order": ["sms", "telegram"], "payment_pending_after_hours": 24},
            "wording": {"payment_pending": {"email_subject": "Pay up", "short_text": "{space_name}: pay {amount}"}}}
    response = client.patch(settings_url(space), body, format="json")
    assert response.status_code == 200, response.data
    assert ReminderRoutingSettings.objects.get(makerspace=space).fallback_order == ["sms", "telegram"]
    assert ReminderWording.objects.get(makerspace=space, kind="payment_pending").short_text == "{space_name}: pay {amount}"
    entry = AuditLog.objects.get(action="messaging.reminder_wording_changed", makerspace=space)
    assert "Pay up" not in str(entry.meta) and entry.meta["fields"] == ["email_subject", "short_text"]
    assert AuditLog.objects.filter(action="messaging.reminder_routing_changed", makerspace=space).count() == 1
    client.patch(settings_url(space), body, format="json")  # no change -> no new audit rows
    assert AuditLog.objects.filter(action__startswith="messaging.reminder_", makerspace=space).count() == 2


def test_blanking_every_field_removes_the_row_and_reverts_to_defaults(space, manager, client):
    client.force_authenticate(manager)
    blank = {"email_subject": "", "email_body": "", "short_text": ""}
    client.patch(settings_url(space), {"wording": {"lapsed": {**blank, "short_text": "x"}}}, format="json")
    assert ReminderWording.objects.filter(makerspace=space).count() == 1
    assert client.patch(settings_url(space), {"wording": {"lapsed": blank}}, format="json").status_code == 200
    assert not ReminderWording.objects.filter(makerspace=space).exists()
    assert AuditLog.objects.filter(action="messaging.reminder_wording_removed", makerspace=space).exists()


@pytest.mark.parametrize("body", [
    {"wording": {"lapsed": {"short_text": "{{ 7*7 }}"}}},
    {"wording": {"lapsed": {"email_subject": "a\nb"}}},
    {"wording": {"nonsense": {"short_text": "x"}}},
    {"routing": {"fallback_order": ["sms", "sms"]}},
    {"routing": {"fallback_order": ["email"]}},
    {"routing": {"payment_pending_after_hours": 100000}},
])
def test_patch_refuses_unsafe_or_unknown_input(space, manager, client, body):
    client.force_authenticate(manager)
    assert client.patch(settings_url(space), body, format="json").status_code == 400
    assert not ReminderWording.objects.filter(makerspace=space).exists()


def test_members_are_refused_and_a_module_off_space_is_404(space, manager, member, client):
    client.force_authenticate(member)
    assert client.get(settings_url(space)).status_code in {403, 404}
    assert client.patch(settings_url(space), {}, format="json").status_code in {403, 404}
    client.force_authenticate(manager)
    space.enabled_modules = [key for key in space.enabled_modules if key != "notifications"]
    space.save()
    assert client.get(settings_url(space)).status_code == 404


def test_preview_renders_sample_values_and_counts_sms_segments(space, manager, client):
    client.force_authenticate(manager)
    response = client.post(preview_url(space), {"kind": "lapsed", "email_subject": "Hi {first_name}",
                                                "short_text": "{space_name} café \U0001f600"}, format="json")
    assert response.status_code == 200
    assert response.data["subject"] == "Hi Alex" and response.data["sms"]["encoding"] == "ucs2"
    assert response.data["sms"]["segments"] == 1
    long = client.post(preview_url(space), {"kind": "lapsed", "short_text": "x" * 170}, format="json")
    assert long.data["sms"]["segments"] == 2 and long.data["sms"]["encoding"] == "gsm7"
    bad = client.post(preview_url(space), {"kind": "lapsed", "short_text": "{oops}"}, format="json")
    assert bad.status_code == 400


# ---- single-message routing ---------------------------------------------------------------------

def reminder_envelope(space, user, key="1"):
    return NotificationEnvelope.objects.create(
        makerspace=space, feature="members", stream="membership", event="payment_due", audience="requester",
        recipient=user, source_kind="reminder.payment_pending", source_id=key, dedup_key=f"test:{space.pk}:{key}")


def leg(envelope, channel, state, **extra):
    return NotificationDelivery.objects.create(
        envelope=envelope, makerspace=envelope.makerspace, channel=channel, target_key=channel,
        provider="builtin", state=state, **extra)


TARGETS = [DeliveryTarget("in_app"), DeliveryTarget("email"), DeliveryTarget("sms"), DeliveryTarget("telegram")]


def channels_of(targets):
    return [t.channel for t in targets]


def test_only_reminder_envelopes_are_routed(space, member):
    envelope = reminder_envelope(space, member)
    assert is_single_route(envelope)
    other = NotificationEnvelope.objects.create(
        makerspace=space, feature="members", event="joined", audience="requester", recipient=member,
        source_kind="membership.lifecycle", source_id="1", dedup_key="test:other")
    assert not is_single_route(other)


def test_one_personal_channel_follows_the_space_fallback_order_with_email_last(space, member):
    envelope = reminder_envelope(space, member)
    ReminderRoutingSettings.objects.create(makerspace=space, fallback_order=["telegram", "sms"])
    assert channels_of(choose(envelope, TARGETS, ["email", "in_app"])) == ["in_app", "telegram"]
    assert channels_of(choose(envelope, [DeliveryTarget("email")], [])) == ["email"]
    assert choose(envelope, [DeliveryTarget("in_app")], []) and channels_of(choose(envelope, [], [])) == []


def test_default_order_prefers_consented_channels_over_email(space, member):
    envelope = reminder_envelope(space, member)
    assert channels_of(choose(envelope, TARGETS, ["email", "in_app"])) == ["in_app", "sms"]


def test_a_live_leg_pins_the_channel_so_quiet_hours_deferral_never_opens_a_second_one(space, member):
    envelope = reminder_envelope(space, member)
    leg(envelope, "sms", "retrying", last_error="quiet_hours", next_attempt_at=timezone.now() + timedelta(hours=6),
        single_route=True)
    assert channels_of(choose(envelope, TARGETS, [])) == ["in_app", "sms"]
    assert not exhausted(envelope)
    # Even when the pinned channel stops being eligible no OTHER channel opens until it is dead.
    assert channels_of(choose(envelope, [t for t in TARGETS if t.channel != "sms"], [])) == ["in_app"]


def test_a_dead_leg_opens_the_next_channel_and_never_reopens_a_tried_one(space, member):
    envelope = reminder_envelope(space, member)
    leg(envelope, "sms", "skipped", last_error="transport_suppressed", single_route=True)  # e.g. STOP
    assert exhausted(envelope)
    assert channels_of(choose(envelope, TARGETS, [])) == ["in_app", "telegram"]
    leg(envelope, "telegram", "failed", single_route=True)
    assert channels_of(choose(envelope, TARGETS, [])) == ["in_app", "email"]
    leg(envelope, "email", "failed", single_route=True)
    assert channels_of(choose(envelope, TARGETS, [])) == ["in_app"]  # nothing left: nothing sent


def test_the_database_allows_only_one_live_single_route_leg_per_envelope(space, member):
    envelope = reminder_envelope(space, member)
    leg(envelope, "sms", "retrying", single_route=True)
    with pytest.raises(IntegrityError), transaction.atomic():
        leg(envelope, "email", "retrying", single_route=True)
    leg(envelope, "in_app", "retrying")  # the inbox record is not a message and is not routed
    NotificationDelivery.objects.filter(channel="sms").update(state="failed")
    leg(envelope, "email", "retrying", single_route=True)  # a dead leg frees the slot


def test_envelope_dedup_key_is_the_per_member_per_period_guard(space, member):
    reminder_envelope(space, member, "7")
    with pytest.raises(IntegrityError), transaction.atomic():
        reminder_envelope(space, member, "7")
