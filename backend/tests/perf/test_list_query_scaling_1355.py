"""First-page query budgets for the public and staff lists."""
from datetime import datetime, timezone

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APIClient

from apps.hardware_requests.models import HardwareRequest
from apps.inventory.models import Category
from apps.operations.models import StockTransfer, StockTransferLine
from tests.perf.test_list_query_budgets import (
    ACCEPTED_QUEUE_BUDGET,
    ACTIVE_LOANS_BUDGET,
    BUDGET,
    PENDING_QUEUE_BUDGET,
    _products,
    warm_throttle_rates,  # noqa: F401 -- autouse fixture
)
from tests.return_helpers import (
    authenticated_client,
    make_accepted_request,
    make_box,
    make_issued_request,
    make_member,
    make_product,
    make_space,
)

pytestmark = pytest.mark.django_db
SMALL_ROWS = 12
LARGE_ROWS = 50
PAGE_SIZE = 24
DUE_AT = datetime(2026, 12, 20, 23, 30, tzinfo=timezone.utc)


def _seed_rows(route, space, manager, total_rows, *, expected_back=False):
    if route == "containers":
        for i in range(total_rows):
            make_box(space, label=f"Box {i:02d}")
        return

    if expected_back:
        space.enabled_features = sorted(set(space.enabled_features or []) | {"inventory.expected_back"})
        space.public_site_enabled = space.public_inventory_enabled = True
        space.timezone = "Asia/Kolkata"
        space.save(update_fields=["enabled_features", "public_site_enabled", "public_inventory_enabled", "timezone"])
        for i in range(total_rows):
            product = make_product(
                space, name=f"Tool {i:02d}", total_quantity=1, available_quantity=1,
                public_show_expected_back=True, public_availability_mode="status_only" if i % 2 else "hidden",
            )
            loan = make_issued_request(space, manager, [(product, 1)])
            HardwareRequest.objects.filter(pk=loan.pk).update(return_due_at=DUE_AT)
        return

    products = _products(space, n=total_rows)
    if route == "stock-transfers":
        for product in products:
            transfer = StockTransfer.objects.create(
                makerspace=space, source_makerspace=space, created_by=manager,
            )
            StockTransferLine.objects.create(transfer=transfer, product=product, quantity=1)
        return

    if route == "public-inventory-categories":
        for i, product in enumerate(products):
            category = Category.objects.create(makerspace=space, name=f"Category {i:02d}", slug=f"category-{i}")
            product.category = category
            product.save(update_fields=["category"])
        return

    if not route.startswith("hardware_requests:"):
        return
    for product in products:
        if route == "hardware_requests:active-loans":
            make_issued_request(space, manager, [(product, 1)])
        else:
            request = make_accepted_request(space, product, 1)
            if route == "hardware_requests:pending-requests":
                HardwareRequest.objects.filter(pk=request.pk).update(status=HardwareRequest.Status.PENDING_APPROVAL)
            if route == "hardware_requests:request-history":
                HardwareRequest.objects.filter(pk=request.pk).update(status=HardwareRequest.Status.REJECTED)


def _measure_list(route, total_rows, *, expected_back=False):
    # Each measurement makes the first request for a fresh tenant and staff account.
    space = make_space(f"scaling-{total_rows}")
    manager = make_member(f"scaling-manager-{total_rows}", space)
    _seed_rows(route, space, manager, total_rows, expected_back=expected_back)
    if route.startswith("public-"):
        client = APIClient()
        url = reverse(route, kwargs={"makerspace_slug": space.slug})
    else:
        client = authenticated_client(manager)
        url = reverse(route, kwargs={"makerspace_id": space.pk})
    with CaptureQueriesContext(connection) as queries:
        response = client.get(url)

    assert response.status_code == 200, response.content[:300]
    page = response.json()
    assert page["count"] == total_rows
    assert len(page["results"]) == min(total_rows, PAGE_SIZE)
    if expected_back:
        assert [row["expected_back_on"] for row in page["results"]] == [
            "2026-12-21" if i % 2 else None for i in range(min(total_rows, PAGE_SIZE))
        ]
    return len(queries)


@pytest.mark.parametrize(("route", "budget", "expected_back"), [
    ("hardware_requests:pending-requests", PENDING_QUEUE_BUDGET, False),
    ("hardware_requests:accepted-requests", ACCEPTED_QUEUE_BUDGET, False),
    ("hardware_requests:active-loans", ACTIVE_LOANS_BUDGET, False),
    ("hardware_requests:request-history", ACCEPTED_QUEUE_BUDGET, False),
    ("public-inventory", BUDGET, False),
    pytest.param("public-inventory", BUDGET, True, id="public-inventory-expected-back"),
    ("public-inventory-categories", BUDGET, False),
    ("admin-inventory", BUDGET, False),
    ("containers", BUDGET, False),
    ("stock-transfers", BUDGET, False),
])
def test_list_query_count_is_constant_as_page_grows(route, budget, expected_back):
    small = _measure_list(route, SMALL_ROWS, expected_back=expected_back)
    large = _measure_list(route, LARGE_ROWS, expected_back=expected_back)

    counts = f"{route} queries for {SMALL_ROWS} rows: {small}; for {LARGE_ROWS} rows: {large}"
    assert small == large, counts
    assert small <= budget and large <= budget, f"{counts}; budget: {budget}"


@pytest.mark.parametrize("filters", [{}, {"sort": "most_used"}, {"sort": "popular"}, {"q": "router"}])
def test_public_inventory_ties_keep_primary_key_order_across_pages(filters):
    space = make_space("scaling-sort-ties")
    product_ids = [make_product(space, name="Router").pk for _ in range(PAGE_SIZE + 2)]
    url = reverse("public-inventory", kwargs={"makerspace_slug": space.slug})
    client = APIClient()

    for page, expected in ((1, product_ids[:PAGE_SIZE]), (2, product_ids[PAGE_SIZE:])):
        response = client.get(url, {**filters, "page": page})
        assert response.status_code == 200, response.content[:300]
        assert response.json()["count"] == len(product_ids)
        assert [row["id"] for row in response.json()["results"]] == expected
