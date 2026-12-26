"""B04 F2-F4 (decision 2196): a transferred ticket carries nothing personal and keeps its admission rules."""
import json
import secrets

import pytest
from django.urls import reverse

from apps.events.models import EventRegistration, EventTicketTransfer
from apps.events.orders_attendees import token_digest
from apps.makerspaces.models import MakerspaceWaiver
from apps.payments.models import Payment
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import place, settings_for, ticketed_event, verified
from tests.events.test_transfers import _offer
from tests.events.ticketing_helpers import event_space

pytestmark = pytest.mark.django_db


def _offered(django_capture_on_commit_callbacks, friend):
    space, event, _staff, ticket = ticketed_event(amount=0)
    owner = verified("owner")
    with django_capture_on_commit_callbacks(execute=True):
        place(owner, event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
    registration = owner.event_registrations.get()
    settings_for(event, transfers_allowed=True)
    with django_capture_on_commit_callbacks(execute=True):
        assert _offer(owner, registration, friend.email).status_code == 201
    token = secrets.token_urlsafe(16)
    EventTicketTransfer.objects.update(token_digest=token_digest(token))
    return space, event, ticket, registration, reverse("member-ticket-transfer-accept", kwargs={"token": token})


def test_new_holder_accepts_the_waiver_and_answers_and_nothing_carries_over(django_capture_on_commit_callbacks):
    friend = verified("friend")
    space, event, _ticket, registration, url = _offered(django_capture_on_commit_callbacks, friend)
    waiver = MakerspaceWaiver.objects.create(makerspace=space, version="1", body="Mind the tools.")
    event.custom_form = [{"id": "diet", "label": "Diet", "type": "short_text", "options": [], "required": True}]
    event.save(update_fields=["custom_form"])
    EventRegistration.objects.filter(pk=registration.pk).update(custom_answers=json.dumps({"diet": "former holder"}))
    client = client_for(friend)

    preview = client.get(url)
    assert preview.data["host_waiver"]["id"] == waiver.pk and preview.data["custom_form"] == event.custom_form
    refused = client.post(url, {"custom_answers": {"diet": "Vegan"}}, format="json")
    assert refused.data["code"] == "host_waiver_required"
    consent = {"host_waiver_id": waiver.pk, "host_waiver_version": "1", "host_waiver_accepted": True}
    assert client.post(url, consent, format="json").status_code == 400  # the required question

    registration.refresh_from_db()
    assert registration.member != friend
    with django_capture_on_commit_callbacks(execute=True):
        accepted = client.post(url, {**consent, "custom_answers": {"diet": "Vegan"}}, format="json")
    assert accepted.status_code == 201, accepted.data
    registration.refresh_from_db()
    assert registration.member == friend
    # Answers are stored as a versioned snapshot; only the new holder's own words are in it.
    assert [(row["id"], row["value"]) for row in registration.custom_answers["answers"]] == [("diet", "Vegan")]
    assert "former holder" not in json.dumps(registration.custom_answers)
    assert registration.host_waiver_id == waiver.pk and registration.host_waiver_accepted_at


@pytest.mark.parametrize("status", ["rejected", "waitlisted"])
def test_an_email_that_already_has_a_row_is_a_typed_refusal(django_capture_on_commit_callbacks, status):
    friend = verified("friend")
    _space, event, _ticket, _registration, url = _offered(django_capture_on_commit_callbacks, friend)
    EventRegistration.objects.create(event=event, name="Friend", email=friend.email, status=status,
                                     registration_audience="accounts")
    refused = client_for(friend).post(url)
    assert refused.status_code == 409 and refused.data["code"] == "already_registered", refused.data


def test_a_member_ticket_goes_only_to_an_active_member(django_capture_on_commit_callbacks):
    friend = verified("friend")
    _space, _event, ticket, registration, url = _offered(django_capture_on_commit_callbacks, friend)
    type(ticket).objects.filter(pk=ticket.pk).update(audience="member")
    refused = client_for(friend).post(url)
    assert refused.data["code"] == "transfer_not_allowed", refused.data
    registration.refresh_from_db()
    assert registration.member != friend


def test_an_unpaid_place_is_not_offered_or_accepted(django_capture_on_commit_callbacks):
    friend = verified("friend")
    space, _event, _ticket, registration, url = _offered(django_capture_on_commit_callbacks, friend)
    Payment.objects.create(makerspace=space, subject_type="event_registration", subject_id=registration.pk,
                           member=registration.member, amount=10, currency="inr",
                           created_by=registration.member)
    refused = client_for(friend).post(url)
    assert refused.status_code == 409 and refused.data["code"] == "payment_settlement_pending", refused.data
    offered = _offer(registration.member, registration, friend.email)
    assert offered.status_code == 409 and offered.data["code"] == "payment_settlement_pending", offered.data


def test_a_crew_place_is_not_offered(django_capture_on_commit_callbacks):
    friend = verified("friend")
    _space, _event, _ticket, registration, _url = _offered(django_capture_on_commit_callbacks, friend)
    EventRegistration.objects.filter(pk=registration.pk).update(is_crew=True)
    offered = _offer(registration.member, registration, friend.email)
    assert offered.status_code == 409 and offered.data["code"] == "transfer_not_allowed", offered.data


def test_a_ticket_booked_through_a_partner_space_moves_to_the_host_member_area(django_capture_on_commit_callbacks):
    friend = verified("friend")
    space, _event, _ticket, registration, url = _offered(django_capture_on_commit_callbacks, friend)
    partner = event_space("partner")
    EventRegistration.objects.filter(pk=registration.pk).update(registered_via_makerspace=partner)
    with django_capture_on_commit_callbacks(execute=True):
        assert client_for(friend).post(url).status_code == 201
    registration.refresh_from_db()
    assert registration.registered_via_makerspace_id == space.pk
    ticket = client_for(friend).get(reverse("member-event-ticket", kwargs={
        "makerspace_id": space.pk, "pk": registration.pk}))
    assert ticket.status_code == 200, ticket.data
