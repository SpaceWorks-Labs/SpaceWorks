"""EVT-FINISH-2 roles and tenancy cells for the member ticketing routes (decisions 733, 1204, 1215, 1232).

Every proof has a HOME CONTROL (rule 1215): the route answers its own authorized caller with a non-404 success, and the foreign
caller or object answers exactly like a missing one (same status, same code, same body) with nothing written.
* place an order: anonymous 401; another space's event under this space's id == a missing event id (404 `not_found`).
* offer a transfer / change a ticket type: anonymous 401; a person who does not hold the ticket (plain account, Space Manager,
  machine manager) 404 `not_found`, exactly a missing registration; the holder succeeds.
* series pass: another space's series under this space's id == a missing series id (404 `not_found`); the buyer succeeds.
* claim / transfer-accept links are bearer tokens: an unknown, malformed or over-long token, and a token already used, all give the
  one 404 `claim_invalid`, a wrong holder 403 `claim_email_mismatch`; the holder of the right verified email succeeds.
"""
import secrets

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events.models import EventOrder, EventOrderSeat, EventRegistration, EventTicketTransfer
from apps.events.orders_attendees import token_digest
from tests.account_split.sweep_g2_helpers import staff_user
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff, place, settings_for, ticketed_event, verified
from tests.events.test_order_write_gate_r41_cx11a import _world
from tests.events.test_series_passes import _series
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
MISSING = 2147483647


def _same(real, missing, expected):
    assert response_pair(real) == response_pair(missing) == expected, (real.data, missing.data)
    assert real.data == missing.data


def _refused_to_everyone_but_the_holder(space, url, body, writes, label):
    """anonymous 401; a plain account, a Space Manager and a machine manager who do not hold the row: 404."""
    before = writes()
    anonymous = APIClient().post(url, body, format="json")
    assert response_pair(anonymous) == (401, "not_authenticated"), anonymous.data
    others = {"account": verified("ef2-acct-" + label), "manager": make_staff(space, "ef2-mgr-" + label),
              "machine": staff_user(space, "ef2-mach-" + label, staff_role="machine_manager")}
    answers = {who: client_for(user).post(url, body, format="json") for who, user in others.items()}
    for who, response in answers.items():
        assert response_pair(response) == (404, "not_found"), (who, response.data)
    assert answers["account"].data == answers["manager"].data == answers["machine"].data
    assert writes() == before


def test_placing_an_order_refuses_an_anonymous_caller_and_takes_a_verified_buyer():
    space, event, _staff, ticket = ticketed_event(amount=0)
    url = reverse("member-event-orders", kwargs={"makerspace_id": space.pk, "event_id": event.pk})
    body = {"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]}
    anonymous = APIClient().post(url, body, format="json")
    assert response_pair(anonymous) == (401, "not_authenticated"), anonymous.data
    assert not EventOrder.objects.exists()
    placed = client_for(verified("ef2-buyer")).post(url, body, format="json")
    assert placed.status_code == 201, placed.data
    assert EventOrder.objects.count() == 1


def test_placing_an_order_answers_another_spaces_event_exactly_like_a_missing_event():
    space, event, _staff, ticket = ticketed_event(amount=0)
    _other, foreign_event, _s, _t = ticketed_event(l6_space("ef2-orders-b"), amount=0)
    buyer = verified("ef2-orders-buyer")
    body = {"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]}

    def url(event_id):
        return reverse("member-event-orders", kwargs={"makerspace_id": space.pk, "event_id": event_id})
    foreign = client_for(buyer).post(url(foreign_event.pk), body, format="json")
    missing = client_for(buyer).post(url(MISSING), body, format="json")
    _same(foreign, missing, (404, "not_found"))
    assert not EventOrder.objects.exists()
    home = client_for(buyer).post(url(event.pk), body, format="json")
    assert home.status_code == 201, home.data
    assert EventOrder.objects.get().event_id == event.pk


def test_a_ticket_transfer_is_offered_only_by_the_holder(django_capture_on_commit_callbacks):
    space, event, _staff, ticket = ticketed_event(amount=0)
    settings_for(event, transfers_allowed=True)
    owner = verified("ef2-tr-owner")
    with django_capture_on_commit_callbacks(execute=True):
        place(owner, event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
    registration = owner.event_registrations.get()
    url = reverse("member-ticket-transfer", kwargs={"makerspace_id": space.pk, "pk": registration.pk})
    body = {"email": "friend@example.test"}
    _refused_to_everyone_but_the_holder(space, url, body, EventTicketTransfer.objects.count, "tr")
    missing = reverse("member-ticket-transfer", kwargs={"makerspace_id": space.pk, "pk": MISSING})
    stranger = client_for(verified("ef2-tr-stranger"))
    _same(stranger.post(url, body, format="json"), stranger.post(missing, body, format="json"), (404, "not_found"))
    with django_capture_on_commit_callbacks(execute=True):
        offered = client_for(owner).post(url, body, format="json")
    assert offered.status_code == 201, offered.data
    assert EventTicketTransfer.objects.get().registration_id == registration.pk


def test_a_ticket_type_is_changed_only_by_the_holder(django_capture_on_commit_callbacks):
    space, buyer, url, body, _status, restored = _world("change-type", django_capture_on_commit_callbacks)
    registration = buyer.event_registrations.get()
    before = registration.ticket_type_id
    _refused_to_everyone_but_the_holder(
        space, url, body, lambda: EventRegistration.objects.values_list("ticket_type_id", flat=True).get(), "ct")
    missing = reverse("member-ticket-change-type", kwargs={"makerspace_id": space.pk, "pk": MISSING})
    stranger = client_for(verified("ef2-ct-stranger"))
    _same(stranger.post(url, body, format="json"), stranger.post(missing, body, format="json"), (404, "not_found"))
    assert EventRegistration.objects.get(pk=registration.pk).ticket_type_id == before
    with django_capture_on_commit_callbacks(execute=True):
        changed = client_for(buyer).post(url, body, format="json")
    assert changed.status_code == 200 and restored(changed.data), changed.data


def test_a_series_pass_answers_another_spaces_series_exactly_like_a_missing_series(django_capture_on_commit_callbacks):
    space, buyer, url, body, _status, _restored = _world("pass", django_capture_on_commit_callbacks)
    other = l6_space("ef2-pass-b")
    foreign_series = _series(other, make_staff(other))

    def pass_url(series_id):
        return reverse("member-series-passes", kwargs={"makerspace_id": space.pk, "series_id": series_id})
    foreign = client_for(buyer).post(pass_url(foreign_series.pk), body, format="json")
    missing = client_for(buyer).post(pass_url(MISSING), body, format="json")
    _same(foreign, missing, (404, "not_found"))
    assert not EventOrder.objects.exists()
    home = client_for(buyer).post(url, body, format="json")
    assert home.status_code == 201, home.data
    assert EventOrder.objects.get().kind == "pass"


def _claim_world(django_capture_on_commit_callbacks):
    space, event, _staff, ticket = ticketed_event(amount=0)
    buyer, friend = verified("ef2-cl-buyer"), verified("ef2-cl-friend")
    with django_capture_on_commit_callbacks(execute=True):
        place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 2}])
    seat = EventOrderSeat.objects.filter(order__event=event, status="unclaimed").first()
    token = secrets.token_urlsafe(16)
    EventOrderSeat.objects.filter(pk=seat.pk).update(claim_token_digest=token_digest(token), attendee_email=friend.email)
    return friend, token, seat


def test_a_seat_claim_link_answers_an_unknown_or_used_token_alike_and_takes_the_right_holder(
        django_capture_on_commit_callbacks):
    friend, token, seat = _claim_world(django_capture_on_commit_callbacks)
    stranger = client_for(verified("ef2-cl-stranger"))

    def claim(client, value):
        return client.post(reverse("member-ticket-claim", kwargs={"token": value}), {}, format="json")
    unknown, malformed = claim(stranger, secrets.token_urlsafe(16)), claim(stranger, "x" * 200)
    assert response_pair(unknown) == (404, "claim_invalid"), unknown.data
    _same(unknown, malformed, (404, "claim_invalid"))
    wrong = claim(stranger, token)
    assert response_pair(wrong) == (403, "claim_email_mismatch"), wrong.data
    assert EventOrderSeat.objects.get(pk=seat.pk).status == "unclaimed"
    with django_capture_on_commit_callbacks(execute=True):
        home = claim(client_for(friend), token)
    assert home.status_code == 201, home.data
    # screens-05-r2 F4: the taker may repeat the request (the answer can be lost); the link is spent for anyone else.
    again = claim(client_for(friend), token)
    assert (again.status_code, again.data) == (201, home.data)
    used = claim(stranger, token)
    _same(used, unknown, (404, "claim_invalid"))


def test_a_transfer_link_answers_an_unknown_or_used_token_alike_and_takes_the_right_holder(
        django_capture_on_commit_callbacks):
    space, event, _staff, ticket = ticketed_event(amount=0)
    settings_for(event, transfers_allowed=True)
    owner, friend = verified("ef2-ta-owner"), verified("ef2-ta-friend")
    with django_capture_on_commit_callbacks(execute=True):
        place(owner, event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
    registration = owner.event_registrations.get()
    with django_capture_on_commit_callbacks(execute=True):
        offered = client_for(owner).post(reverse("member-ticket-transfer", kwargs={
            "makerspace_id": space.pk, "pk": registration.pk}), {"email": friend.email}, format="json")
    assert offered.status_code == 201, offered.data
    token = secrets.token_urlsafe(16)
    EventTicketTransfer.objects.filter(pk=EventTicketTransfer.objects.get().pk).update(token_digest=token_digest(token))
    stranger = client_for(verified("ef2-ta-stranger"))

    def accept(client, value):
        return client.post(reverse("member-ticket-transfer-accept", kwargs={"token": value}))
    unknown, malformed = accept(stranger, secrets.token_urlsafe(16)), accept(stranger, "x" * 200)
    assert response_pair(unknown) == (404, "claim_invalid"), unknown.data
    _same(unknown, malformed, (404, "claim_invalid"))
    wrong = accept(stranger, token)
    assert response_pair(wrong) == (403, "claim_email_mismatch"), wrong.data
    with django_capture_on_commit_callbacks(execute=True):
        home = accept(client_for(friend), token)
    assert home.status_code == 201, home.data
    again = accept(client_for(friend), token)  # screens-05-r2 F4: the taker may repeat it; nobody else
    assert (again.status_code, again.data) == (201, home.data)
    _same(accept(stranger, token), unknown, (404, "claim_invalid"))
    _same(accept(client_for(owner), token), unknown, (404, "claim_invalid"))
    moved = AuditLog.objects.get(action="event.ticket_transferred")  # one row, however often the taker repeats it
    assert (moved.meta["registration_id"], moved.meta["from_member_id"]) == (registration.pk, owner.pk)
    assert EventRegistration.objects.get(pk=registration.pk).member_id == friend.pk
