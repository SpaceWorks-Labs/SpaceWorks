"""MACH-FINISH (rule 1215): foreign == missing WITH a home control, on the bookings routes the mirror sweep only half proves.

The G1 worlds build a real HOME object per route. A FOREIGN staff client addresses the home id and then a missing id: the two
answers are byte-identical and are the concealed ``404 not_found``. Then the HOME caller (owner or staff, whoever the route
serves) calls the same route and gets the route's real success status, so the refusal is not a gate that hides everything.
"""
import pytest
from django.core.cache import cache
from django.urls import reverse

from tests.bookings import context_routes_cx11b_g1 as context
from tests.bookings import member_routes_cx11b_g1 as member
from tests.bookings import organization_routes_cx11b_g1 as organization
from tests.bookings.route_support_cx11b_g1 import world
from tests.flows.sweep_tenancy_support_gmach import MISSING_INT, MISSING_UUID

pytestmark = pytest.mark.django_db
CASES = [
    (context, "admin-request-booking-context", "PUT"), (context, "admin-request-booking-context", "DELETE"),
    (context, "admin-direct-loan-booking-context", "PUT"), (context, "admin-direct-loan-booking-context", "DELETE"),
    (organization, "admin-org-hours-bank-ledger", "POST"),
    (member, "member-booking-cancel", "POST"), (member, "member-booking-checkout", "POST"),
    (member, "member-booking-reschedule", "POST"), (member, "member-booking-rotate-checkin", "POST"),
]


def _absent(kwargs):
    return {k: (v if k == "makerspace_slug" else MISSING_UUID if type(v).__name__ == "UUID" else MISSING_INT)
            for k, v in kwargs.items()}


def _call(w, client, kwargs):
    cache.clear()
    body = w.body() if callable(w.body) else w.body
    return getattr(client, w.route.method.lower())(
        reverse(w.route.name, kwargs=kwargs) + getattr(w, "query_suffix", ""), body, format="json")


@pytest.mark.parametrize("module,name,method", CASES, ids=lambda x: x if isinstance(x, str) else None)
def test_foreign_id_equals_missing_id_and_the_home_caller_succeeds(module, name, method, monkeypatch):
    route = next(r for r in module.ROUTES if r.name == name and r.method == method)
    w = world(route, False)
    module.setup(w, monkeypatch)
    foreign, gone = _call(w, w.foreign, w.kwargs), _call(w, w.foreign, _absent(w.kwargs))
    assert (foreign.status_code, foreign.content) == (gone.status_code, gone.content), (foreign.content, gone.content)
    assert (foreign.status_code, foreign.data["code"]) == (404, "not_found"), (foreign.status_code, foreign.data)
    control = _call(w, w.client, w.kwargs)
    assert control.status_code == route.status, (control.status_code, getattr(control, "data", None))
