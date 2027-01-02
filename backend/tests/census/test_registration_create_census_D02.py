"""Public and own-space collaborative registration retain canonical intent."""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.events.models import Event, EventRegistration
from apps.forms_schema.validation import validate_answers
from apps.makerspaces.models import MakerspaceWaiver
from tests.census.adapters.d02_http import request
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401
from tests.events.checkin_helpers import make_event, make_member, make_space
from tests.events.collab_helpers import collaborate

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_audit]
CASES = {
    "apps.events.views_public.PublicEventRegistrationView:POST": ("public",),
    "apps.events.views_member_events.MemberCollaborativeEventRegistrationView:POST": ("collaborative",),
}


def _registration(world, kind, transport, *, host=None):
    schema = [{"id": "answer", "type": "short_text", "label": "Answer", "required": True, "options": []}]
    event = make_event(host or world.space, registration_audience="accounts", custom_form=schema)
    if host is not None:
        collaborate(event, world.space)
    if kind == "public":
        name, args = "public-event-register", {"makerspace_slug": world.space.slug, "public_token": event.public_token}
    else:
        name, args = "member-collaborative-event-register", {"makerspace_id": world.space.pk, "pk": event.pk}
    values = {"operation_id": str(uuid4()), "custom_answers": {"answer": "First intent"}}
    changed = {"answer": "Different intent"}
    assert validate_answers(schema, values["custom_answers"]) != validate_answers(schema, changed)
    command = request(world, reverse(name, kwargs=args), transport=transport, values=values)
    different = command.changed({"custom_answers": changed})
    first = command.send()
    assert (first.status_code, first.data.get("code")) == (201, None), first.data
    row = EventRegistration.objects.get(event=event, member=world.actor)
    # Decision 1118 B5: the registration answer carries `registration_id`.
    assert (first.status_code, first.data) == (201, {"status": "registered", "registration_id": row.pk}), first.data
    assert (row.status, row.registered_via_makerspace_id) == ("registered", world.space.pk)
    assert row.custom_answers == validate_answers(schema, values["custom_answers"])
    return command, different, first


@pytest.mark.parametrize("kind", ["public", "collaborative"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_registration_create_identical_retry_preserves_the_first_response_and_effects(replay_world, kind, transport):
    command, _different, first = _registration(replay_world, kind, transport)
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data) == (201, first.data)
    unchanged(before)

    EventRegistration.objects.filter(pk=first.data["registration_id"]).update(status=EventRegistration.Status.ATTENDED)
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data) == (201, first.data)
    unchanged(before)


@pytest.mark.parametrize("kind", ["public", "collaborative"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_registration_create_changed_answer_under_the_same_key_is_a_typed_conflict(replay_world, kind, transport):
    command, different, first = _registration(replay_world, kind, transport)
    assert first.status_code == 201
    before = command.effects()
    refused = different.send()
    assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
    unchanged(before)


@pytest.mark.parametrize("kind", ["public", "collaborative"])
def test_registration_replay_conceals_a_transferred_registration_for_either_intent(replay_world, kind, monkeypatch):
    from django.utils import timezone

    from apps.events import transfers
    from tests.events.orders_helpers import settings_for

    command, different, first = _registration(replay_world, kind, "browser")
    recipient = make_member(replay_world.space, "d02-transfer-recipient")
    recipient.email_verified_at = timezone.now()
    recipient.save(update_fields=["email_verified_at"])
    registration = EventRegistration.objects.get(pk=first.data["registration_id"], member=replay_world.actor)
    settings_for(registration.event, transfers_allowed=True, transfer_cutoff_hours=0)
    tokens = []
    monkeypatch.setattr(transfers, "send_offer", lambda transfer, token: tokens.append(token))
    offered = transfers.offer_transfer(registration, actor=replay_world.actor, to_email=recipient.email)
    assert offered.status == "pending" and len(tokens) == 1
    # 60a282af4: nothing personal travels with a ticket, so the new holder answers the required question herself.
    accepted = transfers.accept(tokens[0], user=recipient, values={"custom_answers": {"answer": "Recipient answer"}})
    assert (accepted.pk, accepted.member_id) == (registration.pk, recipient.pk)
    before = command.effects()
    same = command.send()
    changed = different.send()
    assert (same.status_code, same.data.get("code")) == (404, "not_found")
    assert (changed.status_code, changed.data) == (404, same.data)
    unchanged(before)


@pytest.mark.parametrize("kind", ["public", "collaborative"])
def test_registration_replay_keeps_intent_after_legacy_form_switches_to_v2(replay_world, kind):
    command, different, first = _registration(replay_world, kind, "browser")
    event_id = EventRegistration.objects.values_list("event_id", flat=True).get(pk=first.data["registration_id"])
    Event.objects.filter(pk=event_id).update(custom_form={"schema_version": 2, "form_id": str(uuid4()),
        "revision": 1, "questions": [{"id": "answer", "type": "short_text", "label": "Answer", "required": True}]})
    before = command.effects()
    same = command.send()
    assert (same.status_code, same.data) == (201, first.data)
    refused = different.send()
    assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
    unchanged(before)


def test_collaborative_registration_replay_checks_the_current_waiver_before_intent(replay_world):
    host = make_space("d02-waiver-host")
    host.enabled_features = sorted(set(host.enabled_features) | {"events.account_registration"})
    host.save(update_fields=["enabled_features"])
    command, different, _ = _registration(replay_world, "collaborative", "browser", host=host)
    MakerspaceWaiver.objects.create(makerspace=host, version="d02-revised-waiver", body="Revised workshop safety rules.")
    before = command.effects()
    same = command.send()
    changed = different.send()
    assert (same.status_code, same.data.get("code")) == (400, "host_waiver_required")
    assert (changed.status_code, changed.data) == (400, same.data)
    unchanged(before)


def test_public_registration_refuses_an_operation_key_already_used_for_an_order():
    from apps.events.models import EventCommandReceipt
    from tests.events.collab_helpers import client_for
    from tests.events.orders_helpers import order_url, ticketed_event, verified
    from tests.events.ticketing_helpers import public_url
    from tests.modules.test_switch_matrix_objects_ev_support import no_writes

    _, event, _, ticket = ticketed_event()
    buyer = verified("d02-order-key-buyer")
    client, key = client_for(buyer), str(uuid4())
    order = client.post(order_url(event), {"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]},
                        format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert (order.status_code, order.data.get("code")) == (201, None)
    receipt = EventCommandReceipt.objects.get(event=event, actor=buyer, operation_uuid=key)
    assert receipt.response_reference == {"order_id": order.data["order"]["id"]}

    with no_writes(http=True):
        refused = client.post(public_url(event), {"operation_id": key}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
