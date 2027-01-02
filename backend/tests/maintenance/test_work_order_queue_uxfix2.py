"""UX-PRO-FIX-2 (DEEP-UX-4 follow-up 2): work-order queue counts, search and a stable one-order link.

`status_counts` counts every status under the other filters, `q` searches the title or `#number`,
and `id` opens one order on any tab or page. All only narrow the actor's visible rows.
"""
import pytest
from django.urls import reverse

from apps.maintenance.models import WorkOrder
from tests.maintenance.l16_helpers import world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _list(w, **params):
    response = authenticated_client(w.manager).get(reverse("admin-work-orders", args=[w.space.pk]), params)
    assert response.status_code == 200, response.content
    return response.json()


def test_counts_search_and_one_order_link():
    w = world("wo-queue")
    belt = WorkOrder.objects.create(makerspace=w.space, subject_type="machine", machine=w.machine, title="Replace belt")
    oil = WorkOrder.objects.create(makerspace=w.space, subject_type="machine", machine=w.machine, title="Oil rails",
                             status="in_progress")
    done = WorkOrder.objects.create(makerspace=w.space, subject_type="machine", machine=w.machine, title="Belt check",
                                    status="done")

    page = _list(w, status="open,in_progress,on_hold")
    assert {row["id"] for row in page["results"]} == {belt.pk, oil.pk}
    assert page["status_counts"] == {"open": 1, "in_progress": 1, "on_hold": 0, "done": 1, "cancelled": 0}
    searched = _list(w, q="belt")
    assert {row["id"] for row in searched["results"]} == {belt.pk, done.pk}
    assert searched["status_counts"]["in_progress"] == 0
    assert [row["id"] for row in _list(w, q=f"#{done.pk}")["results"]] == [done.pk]
    assert [row["id"] for row in _list(w, id=done.pk)["results"]] == [done.pk]
    bad = authenticated_client(w.manager).get(reverse("admin-work-orders", args=[w.space.pk]), {"id": "x"})
    assert bad.status_code == 400
