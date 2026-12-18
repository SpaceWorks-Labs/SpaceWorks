"""UX-PRO-FIX-2 (DEEP-UX-4 follow-up 1): To-Buy tab counts and search.

`to-buy/counts` counts exactly the rows the list returns -- same scope, same `q` -- per status, with
every status present. A foreign space's rows are never counted, and its staff read zeros (as the list
is empty for them).
"""
import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.procurement.models import ToBuyItem
from tests.machines.route_support_cx11b_g2 import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory]


def _get(client, name, space, **params):
    cache.clear()
    response = client.get(reverse(f"procurement:{name}", args=[space.pk]), params)
    assert response.status_code == 200, response.content
    return response.data


def test_counts_follow_the_list_scope_and_search():
    w = world(False)
    ToBuyItem.objects.create(makerspace=w.space, name="Drill bits", kind="hardware", vendor_name="Toolhouse")
    ToBuyItem.objects.create(makerspace=w.space, name="Solder wire", kind="hardware", status="approved")
    ToBuyItem.objects.create(makerspace=w.space, name="Saw blades", kind="hardware", status="ordered", vendor_name="Toolhouse")
    ToBuyItem.objects.create(makerspace=w.other, name="Foreign drill", kind="hardware")

    counts = _get(w.client, "to-buy-counts", w.space)
    assert counts["status_counts"] == {"requested": 1, "approved": 1, "ordered": 1, "received": 0, "cancelled": 0}
    assert counts["total"] == 3
    searched = _get(w.client, "to-buy-counts", w.space, q="toolhouse")
    assert searched["total"] == 2 and searched["status_counts"]["ordered"] == 1
    assert sorted(row["name"] for row in _get(w.client, "to-buy-list", w.space, q="toolhouse")) == ["Drill bits", "Saw blades"]
    assert [row["name"] for row in _get(w.client, "to-buy-list", w.space, q="drill")] == ["Drill bits"]

    foreign = _get(w.foreign, "to-buy-counts", w.space)
    assert foreign["total"] == 0 and set(foreign["status_counts"].values()) == {0}
