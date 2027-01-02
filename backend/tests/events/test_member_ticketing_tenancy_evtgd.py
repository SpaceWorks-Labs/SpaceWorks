"""EVT-GAP-D: foreign id equals missing id on the member order / ticket routes (the `tenancy` cell).

Every one of these routes resolves its row through the caller (`order.buyer == request.user`, `registration.member ==
request.user`) inside the space in the path. So another person's row, another space's row and a row that never existed must
all give the SAME 404 body, and nothing may be written. Each case drives a VALID body, so a 404 is the lookup and not validation.
"""
import pytest
from django.urls import resolve, reverse

from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, place, quote, ticketed_event, verified
from tests.events.test_order_write_gate_r41_cx11a import _world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
BUMP = 10_000_000


def _missing(url, key):
    match = resolve(url)
    kwargs = {**match.kwargs, key: int(match.kwargs[key]) + BUMP}
    return reverse(match.url_name, kwargs=kwargs)


@pytest.mark.parametrize("route,key", [("attendees", "order_id"), ("chase", "order_id"), ("cancel", "order_id"),
                                       ("seat-claim", "order_id"), ("change-type", "pk")])
def test_another_persons_order_or_registration_answers_exactly_like_a_missing_one(
        route, key, django_capture_on_commit_callbacks):
    space, _buyer, url, body, _ok, _restored = _world(route, django_capture_on_commit_callbacks)
    stranger = verified("stranger")
    before = domain_snapshot()
    theirs = client_for(stranger).post(url, body, format="json")
    absent = client_for(stranger).post(_missing(url, key), body, format="json")
    assert response_pair(theirs) == response_pair(absent) == (404, "not_found"), (theirs.data, absent.data)
    assert theirs.data == absent.data
    assert domain_snapshot() == before


def test_another_spaces_event_answers_exactly_like_a_missing_event_on_quote_and_place():
    space, _event, _staff, ticket = ticketed_event(amount=12)
    _other_space, other_event, _s, _t = ticketed_event(l6_space("evtgd-tenancy-b"), amount=12)
    buyer = verified("buyer")
    lines = [{"ticket_type_id": ticket.pk, "quantity": 1}]
    before = domain_snapshot()
    for name in ("member-event-order-quote", "member-event-orders"):
        def post(event_id):
            return client_for(buyer).post(reverse(name, kwargs={"makerspace_id": space.pk, "event_id": event_id}),
                                          {"tickets": lines}, format="json")
        theirs, absent = post(other_event.pk), post(other_event.pk + BUMP)
        assert response_pair(theirs) == response_pair(absent) == (404, "not_found"), (name, theirs.data, absent.data)
        assert theirs.data == absent.data
    assert domain_snapshot() == before


@pytest.mark.parametrize("route", ["place", "change-type"])
def test_an_anonymous_caller_is_refused_on_the_order_and_ticket_member_routes(route, django_capture_on_commit_callbacks):
    from rest_framework.test import APIClient

    _space, _buyer, url, body, _ok, _restored = _world(route, django_capture_on_commit_callbacks)
    before = domain_snapshot()
    response = APIClient().post(url, body, format="json")
    assert response_pair(response) == (401, "not_authenticated"), response.data
    assert domain_snapshot() == before
