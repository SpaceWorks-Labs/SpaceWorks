"""GAP-MACH2 mirror tenancy sweep over every cx11b G1 bookings route (decisions 1168/1150).

The G1 worlds already build a real HOME object per route with a valid body. Here the FOREIGN staff client calls the home
object's URL and then the same URL with every object id replaced by a missing id: the two answers must be byte-identical
and a refusal. This covers the routes the explicit sweep does not build objects for (loan context, org hours, member side).
"""
import pytest
from django.core.cache import cache
from django.urls import reverse

from tests.bookings import (
    actions_routes_cx11b_g1, admin_routes_cx11b_g1, context_routes_cx11b_g1, grant_routes_cx11b_g1,
    media_routes_cx11b_g1, member_routes_cx11b_g1, organization_routes_cx11b_g1, website_routes_cx11b_g1,
)
from tests.bookings.route_support_cx11b_g1 import world
from tests.flows.sweep_tenancy_support_gmach import MISSING_INT, MISSING_UUID

pytestmark = pytest.mark.django_db
MODULES = (admin_routes_cx11b_g1, actions_routes_cx11b_g1, context_routes_cx11b_g1, grant_routes_cx11b_g1,
           media_routes_cx11b_g1, member_routes_cx11b_g1, organization_routes_cx11b_g1, website_routes_cx11b_g1)
SKIPPED_STANDINGS = {"invitation", "public", "bearer", "account", "personal-list"}  # no foreign object id to hide
CASES = [(m, r) for m in MODULES for r in m.ROUTES
         if r.method != "GET" and r.standing not in SKIPPED_STANDINGS and r.name.partition("-")[0] in {"admin", "member", "booking"}]


def _absent(kwargs):
    return {k: (v if k == "makerspace_slug" else MISSING_UUID if str(type(v).__name__) == "UUID" else MISSING_INT)
            for k, v in kwargs.items()}


def _call(w, client, kwargs):
    cache.clear()
    body = w.body() if callable(w.body) else w.body
    return getattr(client, w.route.method.lower())(
        reverse(w.route.name, kwargs=kwargs) + getattr(w, "query_suffix", ""), body,
        format="multipart" if w.media else "json")


@pytest.mark.parametrize("module,route", CASES, ids=lambda x: getattr(x, "id", None) or x.__name__.rsplit(".", 1)[-1])
def test_foreign_staff_gets_the_same_refusal_for_a_real_id_and_a_missing_id(module, route, monkeypatch):
    w = world(route, False)
    module.setup(w, monkeypatch)
    if not w.kwargs:
        pytest.skip("collection route with no id in the path")
    real, gone = _call(w, w.foreign, w.kwargs), _call(w, w.foreign, _absent(w.kwargs))
    assert (real.status_code, real.content) == (gone.status_code, gone.content), (route.id, real.content[:200], gone.content[:200])
    assert 400 <= real.status_code < 500, (route.id, real.status_code)
