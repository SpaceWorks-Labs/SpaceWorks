"""EVT-GAP-D: member order and ticket commands on a CLOSED event (cancelled or completed), exact answers.

Live proofs: `test_order_write_gate_r41_cx11a.py` (place, attendees, chase, cancel, seat-claim, change-type),
`test_orders.py`, `test_transfers.py`, `test_registration_cancel_api.py`. Observed and decided contract (decision 1172):
a closed event is invisible to NEW sales (quote and place answer the event 404) and refuses every ticket mutation that
needs an open event (change type, transfer offer and accept, bearer claim, member cancel after the deadline), while
the buyer's own order housekeeping on a paid or pending order (assign attendees, chase, cancel an unpaid order)
keeps working. A refusal writes nothing.
Decision 1211 overrides 1172 for ONE case: on a cancelled or completed event the buyer taking their OWN seat is REFUSED,
409 `invalid_transition` (the existing closed-event registration code, no new code), writing no registration; on a
published event the same claim still succeeds.
"""
import secrets

import pytest
from django.urls import reverse

from apps.events.models import Event, EventOrder, EventOrderSeat, EventRegistration, EventTicketTransfer
from apps.events.orders_attendees import token_digest
from apps.payments.models import Payment
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import place, quote, settings_for, ticketed_event, verified
from tests.events.test_order_write_gate_r41_cx11a import _world
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
CLOSED = ["cancelled", "completed"]


def close(space, status):
    Event.objects.filter(makerspace=space).update(status=status)


@pytest.mark.parametrize("status", CLOSED)
@pytest.mark.parametrize("route", ["attendees", "chase", "cancel"])
def test_buyer_order_housekeeping_still_applies_on_a_closed_event(route, status, django_capture_on_commit_callbacks):
    space, buyer, url, body, expected, restored = _world(route, django_capture_on_commit_callbacks)
    close(space, status)
    with django_capture_on_commit_callbacks(execute=True):
        response = member_client(buyer, False).post(url, body, format="json")
    assert response_pair(response) == (expected, None), response.data
    assert restored(response.data)


# Decision 1207: the buyer-owned path skips the claim-link email check (fixed in orders_claims._claim).
def test_buyer_takes_their_own_seat_on_a_live_event(django_capture_on_commit_callbacks):
    space, buyer, url, body, expected, restored = _world("seat-claim", django_capture_on_commit_callbacks)
    close(space, "published")
    with django_capture_on_commit_callbacks(execute=True):
        response = member_client(buyer, False).post(url, body, format="json")
    assert response_pair(response) == (expected, None), response.data
    assert restored(response.data)


# Decision 1211 (overrides 1172 here): a closed event refuses the buyer's own seat claim and writes nothing.
@pytest.mark.parametrize("status", CLOSED)
def test_buyer_cannot_take_their_own_seat_on_a_closed_event(status, django_capture_on_commit_callbacks):
    space, buyer, url, body, _expected, _restored = _world("seat-claim", django_capture_on_commit_callbacks)
    close(space, status)
    registrations = EventRegistration.objects.count()
    with django_capture_on_commit_callbacks(execute=True):
        response = member_client(buyer, False).post(url, body, format="json")
    assert response_pair(response) == (409, "invalid_transition"), response.data
    assert EventOrderSeat.objects.get().registration_id is None
    assert EventRegistration.objects.count() == registrations


@pytest.mark.parametrize("status", CLOSED)
def test_a_closed_event_takes_no_new_quote_and_no_new_order(status):
    space, event, _staff, ticket = ticketed_event(amount=12)
    close(space, status)
    buyer = verified("buyer")
    lines = [{"ticket_type_id": ticket.pk, "quantity": 1}]
    for response in (quote(buyer, event, lines), place(buyer, event, lines)):
        assert response_pair(response) == (404, "not_found"), response.data
    assert not EventOrder.objects.exists() and not Payment.objects.exists()


@pytest.mark.parametrize("status", CLOSED)
def test_ticket_type_change_is_refused_on_a_closed_event(status, django_capture_on_commit_callbacks):
    space, buyer, url, body, _expected, _restored = _world("change-type", django_capture_on_commit_callbacks)
    registration = buyer.event_registrations.get()
    before = registration.ticket_type_id
    close(space, status)
    response = member_client(buyer, False).post(url, body, format="json")
    assert response_pair(response) == (409, "transfer_not_allowed"), response.data
    registration.refresh_from_db()
    assert registration.ticket_type_id == before


@pytest.mark.parametrize("status", CLOSED)
def test_transfer_claim_and_member_cancel_are_refused_on_a_closed_event(status, django_capture_on_commit_callbacks):
    space, event, _staff, ticket = ticketed_event(amount=0)
    settings_for(event, transfers_allowed=True)
    owner, friend = verified("owner"), verified("friend")
    with django_capture_on_commit_callbacks(execute=True):
        place(owner, event, [{"ticket_type_id": ticket.pk, "quantity": 2}])
    registration = owner.event_registrations.get()
    with django_capture_on_commit_callbacks(execute=True):
        offered = client_for(owner).post(reverse("member-ticket-transfer", kwargs={
            "makerspace_id": space.pk, "pk": registration.pk}), {"email": friend.email}, format="json")
    assert response_pair(offered) == (201, None), offered.data
    transfer = EventTicketTransfer.objects.get()
    token = secrets.token_urlsafe(16)
    EventTicketTransfer.objects.filter(pk=transfer.pk).update(token_digest=token_digest(token))
    seat = EventOrderSeat.objects.filter(order__event=event, status="unclaimed").first()
    claim_token = secrets.token_urlsafe(16)
    EventOrderSeat.objects.filter(pk=seat.pk).update(claim_token_digest=token_digest(claim_token), attendee_email=friend.email)
    transfer_status, seat_status = EventTicketTransfer.objects.get(pk=transfer.pk).status, seat.status
    close(space, status)
    refusals = [
        (client_for(friend).post(reverse("member-ticket-transfer-accept", kwargs={"token": token})),
         (409, "transfer_not_allowed")),
        (client_for(friend).post(reverse("member-ticket-claim", kwargs={"token": claim_token}), {}, format="json"),
         (409, "invalid_transition")),
        (client_for(owner).post(reverse("member-ticket-transfer", kwargs={
            "makerspace_id": space.pk, "pk": registration.pk}), {"email": "other@example.test"}, format="json"),
         (409, "transfer_not_allowed")),
        (client_for(owner).post(reverse("member-event-registration-cancel", kwargs={
            "makerspace_id": space.pk, "pk": registration.pk}), {}, format="json"), (409, "invalid_transition")),
    ]
    for response, expected in refusals:
        assert response_pair(response) == expected, response.data
    assert EventTicketTransfer.objects.get(pk=transfer.pk).status == transfer_status
    assert EventOrderSeat.objects.get(pk=seat.pk).status == seat_status
    registration.refresh_from_db()
    assert (registration.status, registration.member_id) == ("registered", owner.pk)
    assert EventTicketTransfer.objects.count() == 1 and EventRegistration.objects.filter(member=friend).count() == 0
