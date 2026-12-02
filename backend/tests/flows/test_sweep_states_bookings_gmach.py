"""GAP-MACH2 states sweep: bookings staff routes in their closed states (decisions 1136/1137/1150/1168).

The cx11b G1 worlds give every route a real home object and a valid body, proved to succeed while the object is live
(cited for the live cells). Here the SAME call is replayed after the object is moved into each closed state, and the exact
(status, code, resulting state) is pinned in sweep_states_bookings_gmach_expected.json after review against the decided
typed refusals (B4 codes, 1124 space_has_live_bookings). Without the json the run only prints what it saw (discovery).
"""
import json
from datetime import timedelta
from pathlib import Path

import pytest
from django.core.cache import cache

from apps.bookings.models import BookableSpace, Booking
from tests.bookings import (
    actions_routes_cx11b_g1, admin_routes_cx11b_g1, context_routes_cx11b_g1, grant_routes_cx11b_g1, media_routes_cx11b_g1,
    member_routes_cx11b_g1, organization_routes_cx11b_g1, website_routes_cx11b_g1,
)
from tests.bookings.route_support_cx11b_g1 import send, world
from tests.flows.sweep_tenancy_support_gmach import pair
from django.urls import reverse

pytestmark = pytest.mark.django_db
BOOKING_NAMES = {"admin-booking-approve", "admin-booking-reject", "admin-booking-cancel", "admin-booking-complete",
                 "admin-booking-no-show", "admin-booking-details-edit", "admin-booking-time-edit", "admin-booking-restore",
                 "member-booking-cancel", "member-booking-reschedule", "member-booking-checkout", "member-booking-rotate-checkin"}
BOOKING_STATES = ("pending", "confirmed", "confirmed_ended", "rejected", "cancelled", "completed", "no_show")
MODULES = (admin_routes_cx11b_g1, actions_routes_cx11b_g1, website_routes_cx11b_g1, media_routes_cx11b_g1, grant_routes_cx11b_g1,
           context_routes_cx11b_g1, organization_routes_cx11b_g1, member_routes_cx11b_g1)  # the last five: GAP-MACH2B
ROOM_SKIP = {"admin-bookable-space-list-create", "admin-booking-website-release"}  # release: 400 validation, state never reached  # a collection create has no space of its own to close
CASES = []
for module in MODULES:
    for route in module.ROUTES:
        if route.method == "GET" or route.name.startswith("public-") or (
                route.standing != "private" and route.name not in BOOKING_NAMES):
            continue
        if route.name in BOOKING_NAMES:
            CASES += [(module, route, state) for state in BOOKING_STATES]
        elif route.name not in ROOM_SKIP:
            CASES.append((module, route, "room_inactive"))


def _expected():
    path = Path(__file__).with_name("sweep_states_bookings_gmach_expected.json")
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


EXPECTED = _expected()


def _put_in(w, state):
    row, now = w.booking, w.now
    past = {"starts_at": now - timedelta(hours=2), "ends_at": now - timedelta(hours=1)}
    if state == "room_inactive":
        BookableSpace.objects.filter(pk=w.room.pk).update(is_active=False)
    elif state == "confirmed_ended":
        Booking.objects.filter(pk=row.pk).update(status="confirmed", **past)
    elif state in ("completed", "no_show"):
        Booking.objects.filter(pk=row.pk).update(status=state, **past)
    elif state != "confirmed":
        Booking.objects.filter(pk=row.pk).update(status=state)


@pytest.mark.parametrize("module,route,state", CASES, ids=lambda x: x if isinstance(x, str) else getattr(x, "id", None))
def test_route_in_a_closed_state_gives_the_exact_typed_outcome(module, route, state, monkeypatch):
    w = world(route, False)
    module.setup(w, monkeypatch)
    w.url = reverse(route.name, kwargs=w.kwargs) + getattr(w, "query_suffix", "")
    _put_in(w, state)
    cache.clear()
    response = send(w, w.client)
    w.booking.refresh_from_db()
    w.room.refresh_from_db()
    occurrences = [[o.get("status"), o.get("code")] for o in (getattr(response, "data", None) or {}).get("occurrences", [])]         if isinstance(getattr(response, "data", None), dict) else []
    observed = [response.status_code, pair(response)[1], w.booking.status, w.room.is_active, occurrences]
    key = f"{route.id}|{state}"
    if EXPECTED is None or key not in EXPECTED:
        print("SWEEPOBS:" + json.dumps([key, observed]) + " DATA:" + json.dumps(str(getattr(response, "data", ""))[:200]))
        if EXPECTED is not None:
            pytest.skip("GAP-MACH2B discovery: not yet pinned")
    else:
        assert observed == EXPECTED[key], (key, observed)
