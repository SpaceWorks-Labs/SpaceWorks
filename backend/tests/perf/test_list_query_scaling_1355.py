"""The staff queue query budgets must hold as the first page grows."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.hardware_requests.models import HardwareRequest
from tests.perf.test_list_query_budgets import (
    ACCEPTED_QUEUE_BUDGET,
    ACTIVE_LOANS_BUDGET,
    PENDING_QUEUE_BUDGET,
    ROWS,
    _products,
)
from tests.return_helpers import (
    authenticated_client,
    make_accepted_request,
    make_issued_request,
    make_member,
    make_space,
)

pytestmark = pytest.mark.django_db
SMALL_ROWS = 12
PAGE_SIZE = 24


def _measure_queue(route, total_rows):
    # Each measurement makes the first request for a fresh tenant and staff account.
    space = make_space(f"scaling-{total_rows}")
    manager = make_member(f"scaling-manager-{total_rows}", space)
    client = authenticated_client(manager)
    for product in _products(space, n=total_rows):
        if route == "active-loans":
            make_issued_request(space, manager, [(product, 1)])
        else:
            request = make_accepted_request(space, product, 1)
            if route == "pending-requests":
                HardwareRequest.objects.filter(pk=request.pk).update(
                    status=HardwareRequest.Status.PENDING_APPROVAL
                )

    url = reverse(f"hardware_requests:{route}", kwargs={"makerspace_id": space.pk})
    with CaptureQueriesContext(connection) as queries:
        response = client.get(url)

    assert response.status_code == 200, response.content[:300]
    page = response.json()
    assert page["count"] == total_rows
    assert len(page["results"]) == min(total_rows, PAGE_SIZE)
    return len(queries)


@pytest.mark.parametrize(("route", "budget"), [
    ("pending-requests", PENDING_QUEUE_BUDGET),
    ("accepted-requests", ACCEPTED_QUEUE_BUDGET),
    ("active-loans", ACTIVE_LOANS_BUDGET),
])
def test_queue_query_count_is_constant_as_page_grows(route, budget):
    small = _measure_queue(route, SMALL_ROWS)
    large = _measure_queue(route, ROWS)

    counts = f"{route} queries for {SMALL_ROWS} rows: {small}; for {ROWS} rows: {large}"
    assert small == large, counts
    assert small <= budget and large <= budget, f"{counts}; budget: {budget}"
