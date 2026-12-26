"""B04-r2 F2 (decision 2246): a bought seat on an event with questions or a waiver can be claimed."""
import secrets

import pytest
from django.urls import reverse

from apps.events.models import EventOrder, EventOrderSeat, EventRegistration
from apps.events.orders_attendees import token_digest
from apps.events.transfer_recipient import claim_requirements
from apps.makerspaces.models import MakerspaceWaiver
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import order_payment, place, settle_offline, ticketed_event, verified

pytestmark = pytest.mark.django_db

QUESTION = [{"id": "diet", "label": "Diet", "type": "short_text", "options": [], "required": True}]


def _bought(django_capture_on_commit_callbacks, *, paid=True):
    """A two-seat paid order on an event with a required question; returns the friend's claim link."""
    _space, event, staff, ticket = ticketed_event(amount=10)
    event.custom_form = QUESTION
    event.save(update_fields=["custom_form"])
    buyer, friend = verified("buyer"), verified("friend")
    with django_capture_on_commit_callbacks(execute=True):
        response = place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 2}],
                         buyer_attends=True, attendees=[friend.email])
    assert response.status_code == 201, response.data
    order = EventOrder.objects.get()
    if paid:
        with django_capture_on_commit_callbacks(execute=True):
            settle_offline(order_payment(order), staff)
    mine = EventOrderSeat.objects.get(attendee_email=buyer.email)
    theirs = EventOrderSeat.objects.get(attendee_email=friend.email)
    token = secrets.token_urlsafe(16)
    EventOrderSeat.objects.filter(pk=theirs.pk).update(claim_token_digest=token_digest(token))
    own = reverse("member-order-seat-claim", kwargs={
        "makerspace_id": event.makerspace_id, "order_id": order.pk, "seat_id": mine.pk})
    return event, buyer, friend, own, reverse("member-ticket-claim", kwargs={"token": token})


def test_attendee_and_buyer_answer_the_question_to_take_their_seats(django_capture_on_commit_callbacks):
    event, buyer, friend, own, link = _bought(django_capture_on_commit_callbacks)
    assert not EventRegistration.objects.exists()  # settlement leaves both seats to their people

    for person, url in ((friend, link), (buyer, own)):
        client = client_for(person)
        assert client.get(url).data["custom_form"] == QUESTION
        assert client.post(url, {}, format="json").status_code == 400
        with django_capture_on_commit_callbacks(execute=True):
            taken = client.post(url, {"custom_answers": {"diet": "Vegan"}}, format="json")
        assert taken.status_code == 201, taken.data
        assert EventRegistration.objects.get(member=person).custom_answers == {"version": 1, "answers": [
            {"id": "diet", "label": "Diet", "type": "short_text", "value": "Vegan"}]}


def test_an_unpaid_seat_cannot_be_claimed(django_capture_on_commit_callbacks):
    _event, buyer, friend, own, link = _bought(django_capture_on_commit_callbacks, paid=False)
    for person, url in ((friend, link), (buyer, own)):
        refused = client_for(person).post(url, {"custom_answers": {"diet": "Vegan"}}, format="json")
        assert refused.data["code"] == "claim_invalid", refused.data
    assert not EventRegistration.objects.exists()


def test_a_minor_without_consent_keeps_the_paid_seat_unclaimed(django_capture_on_commit_callbacks, monkeypatch):
    _event, _buyer, friend, _own, link = _bought(django_capture_on_commit_callbacks)
    monkeypatch.setattr("apps.makerspaces.minors_guard.evaluate",
                        lambda *args, **kwargs: ("guardian_consent_required", "A guardian must sign.", 403))
    refused = client_for(friend).post(link, {"custom_answers": {"diet": "Vegan"}}, format="json")
    assert refused.status_code == 403 and refused.data["code"] == "guardian_consent_required", refused.data
    assert not EventRegistration.objects.exists()
    assert EventOrderSeat.objects.get(attendee_email=friend.email).status == EventOrderSeat.Status.UNCLAIMED


@pytest.mark.parametrize("audience,asked", [("participating_organizations", True), ("accounts", False)])
def test_the_waiver_is_asked_where_signup_would_ask_it(audience, asked):
    space, event, _staff, _ticket = ticketed_event()
    waiver = MakerspaceWaiver.objects.create(makerspace=space, version="1", body="Mind the tools.")
    event.registration_audience = audience
    found = claim_requirements(event, verified("someone"))["host_waiver"]
    assert (found == {"id": waiver.pk, "version": "1", "body": "Mind the tools."}) if asked else found is None
