"""Flow audit 1.0.0 (lane FLOW-EVENTS): role, tenancy and state conditions over HTTP for the edit routes.

Routes: admin-event-ticket-detail (PATCH/DELETE), admin-event-series-detail (PATCH), the check-in list detail (PATCH).
Each route is driven as a space manager (allowed), a plain member (refused), and another space's manager, whose answer
for a real id must be identical to the answer for a missing id (no existence oracle, decision 733).
"""
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.events.models import EventCheckInList, EventRegistration
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff, place, ticketed_event, verified

pytestmark = pytest.mark.django_db

_ANY_REFUSAL = (403, 404)


def _space(slug):
    return l6_space(slug, features=["events.orders", "events.seat_holds", "events.checkin_lists", "events.addons"])


def _outsider_and_member(slug):
    other = _space(slug + "-other")
    return client_for(make_staff(other, "outsider")), client_for(verified(slug + "-member"))


def _body(response):
    return response.content.decode()


# --- ticket types ---------------------------------------------------------------------------------------------

def test_ticket_detail_edit_role_and_tenancy_matrix():
    space, event, staff, ticket = ticketed_event(space=_space("fevt-tk"), amount=10)
    outsider, member = _outsider_and_member("fevt-tk")
    url = reverse("admin-event-ticket-detail", kwargs={"pk": ticket.pk})
    missing = reverse("admin-event-ticket-detail", kwargs={"pk": 999999})
    for verb in ("patch", "delete"):
        assert getattr(member, verb)(url, {"name": "x"}, format="json").status_code in _ANY_REFUSAL
        real = getattr(outsider, verb)(url, {"name": "x"}, format="json")
        gone = getattr(outsider, verb)(missing, {"name": "x"}, format="json")
        assert real.status_code == gone.status_code == 404 and _body(real) == _body(gone)
    assert client_for(staff).patch(url, {"name": "Renamed"}, format="json").status_code == 200
    ticket.refresh_from_db()
    assert ticket.name == "Renamed"


@pytest.mark.usefixtures("events_rail")  # the pending order must hold its seat (decision 2144)
def test_ticket_detail_edit_is_refused_by_state_once_an_order_line_references_it():
    space, event, staff, ticket = ticketed_event(space=_space("fevt-tk2"), amount=10, capacity=5, ticket_capacity=5)
    place(verified("tk2-buyer"), event, [{"ticket_type_id": ticket.pk, "quantity": 2}])
    api = client_for(staff)
    url = reverse("admin-event-ticket-detail", kwargs={"pk": ticket.pk})
    reprice = api.patch(url, {"amount": "12.00"}, format="json")
    assert reprice.status_code == 409 and "ticket_type_referenced" in _body(reprice)
    assert api.delete(url).status_code == 409
    below = api.patch(url, {"capacity": 1}, format="json")  # 2 seats are held by the order
    assert below.status_code == 400
    assert api.patch(url, {"capacity": 2}, format="json").status_code == 200
    assert api.patch(url, {"capacity": 0}, format="json").status_code == 200  # 0 = unlimited
    ticket.refresh_from_db()
    assert ticket.amount == Decimal("10.00")


# --- series ----------------------------------------------------------------------------------------------------

def test_series_detail_edit_role_and_tenancy_matrix():
    from tests.events.test_event_series import create_daily_series, make_manager
    space = _space("fevt-sr")
    manager = make_manager(space)
    series, _created = create_daily_series(space, manager)
    outsider, member = _outsider_and_member("fevt-sr")
    url = reverse("admin-event-series-detail", kwargs={"pk": series.pk})
    missing = reverse("admin-event-series-detail", kwargs={"pk": 999999})
    assert member.patch(url, {"title": "x"}, format="json").status_code in _ANY_REFUSAL
    real = outsider.patch(url, {"title": "x"}, format="json")
    gone = outsider.patch(missing, {"title": "x"}, format="json")
    assert real.status_code == gone.status_code == 404 and _body(real) == _body(gone)
    assert client_for(manager).patch(url, {"title": "Studio nights"}, format="json").status_code == 200
    series.refresh_from_db()
    assert series.title == "Studio nights"


def test_series_capacity_edit_over_http_refuses_below_registrations_with_a_typed_409():
    from tests.events.test_event_series import create_daily_series, make_manager
    space = _space("fevt-sr2")
    manager = make_manager(space)
    series, created = create_daily_series(space, manager)
    occurrence = created[0]
    for index in range(3):
        guest = verified(f"sr2-guest-{index}")
        EventRegistration.objects.create(event=occurrence, member=guest, name=guest.username, email=guest.email,
                                         phone=guest.phone, status="registered")
    api = client_for(manager)
    url = reverse("admin-event-series-detail", kwargs={"pk": series.pk})
    refused = api.patch(url, {"capacity": 2}, format="json")
    assert refused.status_code == 409
    series.refresh_from_db()
    assert series.capacity != 2
    assert api.patch(url, {"capacity": 3}, format="json").status_code == 200


# --- check-in lists ---------------------------------------------------------------------------------------------

def _list_url(event, row):
    return reverse("events-programme-admin-checkin-list-detail", kwargs={"pk": event.pk, "list_id": row.pk})


def _make_list(event, staff, **values):
    return EventCheckInList.objects.create(makerspace=event.makerspace, event=event, created_by=staff,
                                           name=values.pop("name", "Lunch"), **values)


def test_checkin_list_edit_role_and_tenancy_matrix():
    space, event, staff, _ticket = ticketed_event(space=_space("fevt-cl"), amount=0)
    row = _make_list(event, staff)
    outsider, member = _outsider_and_member("fevt-cl")
    missing = reverse("events-programme-admin-checkin-list-detail", kwargs={"pk": event.pk, "list_id": 999999})
    assert member.patch(_list_url(event, row), {"name": "x"}, format="json").status_code in _ANY_REFUSAL
    real = outsider.patch(_list_url(event, row), {"name": "x"}, format="json")
    gone = outsider.patch(missing, {"name": "x"}, format="json")
    assert real.status_code == gone.status_code and real.status_code in _ANY_REFUSAL
    assert client_for(staff).patch(_list_url(event, row), {"name": "Dinner"}, format="json").status_code == 200


def test_checkin_list_edit_by_state_live_archived_restored_and_lowered_allowance():
    space, event, staff, _ticket = ticketed_event(space=_space("fevt-cl2"), amount=0)
    row = _make_list(event, staff, per_person=2)
    guest = verified("cl2-guest")
    registration = EventRegistration.objects.create(event=event, member=guest, name=guest.username, email=guest.email,
                                                    phone=guest.phone, status="registered")
    api = client_for(staff)
    scan_url = reverse("events-programme-admin-checkin-list-scan", kwargs={"pk": event.pk, "list_id": row.pk})
    import uuid
    first = api.post(scan_url, {"registration_id": registration.pk, "operation_id": str(uuid.uuid4())}, format="json")
    assert first.status_code in (200, 201), _body(first)
    # Lowering the allowance below what was already collected is allowed and simply closes further collection.
    assert api.patch(_list_url(event, row), {"per_person": 1}, format="json").status_code == 200
    second = api.post(scan_url, {"registration_id": registration.pk, "operation_id": str(uuid.uuid4())}, format="json")
    assert second.status_code >= 400 and "already_collected" in _body(second)
    assert EventCheckInList.objects.get(pk=row.pk).scans.filter(undone_at__isnull=True).count() == 1
    # Archived: read-only (edit and scan refused), restore brings it back.
    assert api.patch(_list_url(event, row), {"archive": True}, format="json").status_code == 200
    refused_edit = api.patch(_list_url(event, row), {"name": "Nope"}, format="json")
    assert refused_edit.status_code >= 400 and "list_archived" in _body(refused_edit)
    refused_scan = api.post(scan_url, {"registration_id": registration.pk, "operation_id": str(uuid.uuid4())},
                            format="json")
    assert refused_scan.status_code >= 400 and "list_archived" in _body(refused_scan)
    assert api.patch(_list_url(event, row), {"restore": True}, format="json").status_code == 200
    assert EventCheckInList.objects.get(pk=row.pk).archived_at is None

