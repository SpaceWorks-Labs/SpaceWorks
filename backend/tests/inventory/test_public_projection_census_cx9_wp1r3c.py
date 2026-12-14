"""Public resolver/serializer census: publication, switch restoration and disclosure."""
from datetime import datetime, timezone as dt_timezone
from zoneinfo import ZoneInfo

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.hardware_requests.models import HardwareRequest
from apps.inventory.models import Category, PublicAvailabilityMode
from apps.inventory.serializers import PublicCategorySerializer, PublicProductSerializer
from apps.makerspaces.capabilities import FEATURES
from tests.inventory.qr_census_support_cx9_wp1r3c import operations, rows, world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.operations.route_support_cx11b_g4 import send
from tests.public_inventory_helpers import PUBLIC_PRODUCT_FIELDS
from tests.return_helpers import make_issued_request

pytestmark = [pytest.mark.django_db, pytest.mark.area_public_inventory]
# The signed-in watch projection has its own owner-scoped census.
READS = tuple(op for op in operations("public") if op[1] == "GET" and op[0] != "public-inventory-watch")


def url(operation, space, product):
    kwargs = {"makerspace_slug": space.slug}
    if operation[0] == "public-inventory-detail":
        kwargs["pk"] = product.pk
    return reverse(f"v1:{operation[0]}", kwargs=kwargs)


def product_row(operation, response):
    return response.data["results"][0] if operation[0] == "public-inventory" else response.data


def test_public_field_registry_has_only_reviewed_disclosure_fields():
    assert set(PublicProductSerializer().fields) == PUBLIC_PRODUCT_FIELDS
    assert set(PublicCategorySerializer().fields) == {"id", "name", "slug", "icon", "display_order", "product_count"}
    assert set(PublicAvailabilityMode.values) == {"hidden", "exact_count", "status_only"}
    assert {key for key in FEATURES if key.startswith("inventory.") and (
        "expected_back" in key or "notify_when_back" in key)} == {"inventory.expected_back", "inventory.notify_when_back"}


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", READS)
@pytest.mark.parametrize("mode", PublicAvailabilityMode.values)
@pytest.mark.parametrize("event_only", [False, True])
def test_every_public_projection_obeys_the_full_serializer_allowlist_and_count_mode(native, operation, mode, event_only):
    space, _, client, product, _, qr = world(native)
    category = Category.objects.create(makerspace=space, name="Meters", slug="meters")
    product.category, product.storage_location = category, "PRIVATE-VAULT-975"
    product.event_only, product.public_availability_mode, product.show_public_count = event_only, mode, False
    product.save(update_fields=["category", "storage_location", "event_only", "public_availability_mode", "show_public_count"])
    before = rows()
    for count_visible in (False, True):
        if count_visible:
            product.show_public_count = True
            product.save(update_fields=["show_public_count"])
            before = rows()
        with no_domain_writes():
            response = send(client, "GET", url(operation, space, product))
            anonymous = send(APIClient(), "GET", url(operation, space, product))
        assert response_pair(response) == response_pair(anonymous) == (200, None)
        assert response.data == anonymous.data
        if operation[0] == "public-inventory-categories":
            # CENSUS-D10-1: public categories use the repo-wide 24-row envelope; the row allowlist is unchanged.
            assert response.data == {"count": 1, "next": None, "previous": None, "results": [
                {"id": category.pk, "name": "Meters", "slug": "meters", "display_order": 0, "icon": "", "product_count": 1}]}
        else:
            data = product_row(operation, response)
            assert set(data) == set(PublicProductSerializer().fields) == PUBLIC_PRODUCT_FIELDS
            expected = None if mode == "hidden" else {
                "mode": "status_only" if event_only or mode == "status_only" or not count_visible else "exact_count",
                "label": "Lent at events only" if event_only else "Available"}
            if expected is not None and expected["mode"] == "exact_count":
                expected["count"] = 10
            assert data["availability"] == expected
        for secret in ("PRIVATE-VAULT-975", qr.payload, "scan_history", "requester", "evidence", "box_id", "borrower_history"):
            assert secret not in response.content.decode()
        assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", READS)
@pytest.mark.parametrize("key", ["public_inventory", "loans.enabled", "public_site_enabled", "public_inventory_enabled"])
def test_all_public_read_operations_restore_the_same_projection_and_rows(native, operation, key):
    space, _, client, product, _, _ = world(native)
    Category.objects.create(makerspace=space, name="Empty", slug="empty")
    endpoint = url(operation, space, product)
    baseline = send(client, "GET", endpoint)
    assert response_pair(baseline) == (200, None)
    before = rows()
    if key.startswith("public_") and key.endswith("_enabled"):
        setattr(space, key, False)
        space.save(update_fields=[key])
        restore = None
    else:
        restore = switch(space, key)
    with no_domain_writes():
        response = send(client, "GET", endpoint)
    assert response_pair(response) == (404, "not_found" if restore is None else "module_disabled")
    if restore is not None:
        assert response.data["module"] == "public_inventory"
        switch(space, key, original=restore)
    else:
        setattr(space, key, True)
        space.save(update_fields=[key])
    with no_domain_writes():
        restored = send(client, "GET", endpoint)
    assert response_pair(restored) == (200, None)
    assert restored.data == baseline.data
    assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", READS)
def test_each_read_projection_is_independent_of_optional_notification_account_and_event_consumers(native, operation):
    space, _, client, product, _, _ = world(native)
    endpoint = url(operation, space, product)
    baseline = send(client, "GET", endpoint)
    assert response_pair(baseline) == (200, None)
    before = rows()
    for key in ("notifications", "member_accounts", "events", "qr_print_batches", "devices"):
        original = switch(space, key)
        for disabled in (True, False):
            if not disabled:
                switch(space, key, original=original)
            with no_domain_writes():
                response = send(client, "GET", endpoint)
            assert response_pair(response) == (200, None)
            assert response.data == baseline.data
            assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", [op for op in READS if op[0] != "public-inventory-categories"])
@pytest.mark.parametrize("zone", ["Asia/Kolkata", "America/New_York"])
@pytest.mark.parametrize("utc_hour", [3, 5, 6, 23])
def test_expected_back_is_only_the_local_date_across_midnight_and_dst_and_restores(native, operation, zone, utc_hour):
    space, actor, client, product, _, _ = world(native)
    space.timezone = zone
    space.save(update_fields=["timezone"])
    product.public_show_expected_back = True
    product.save(update_fields=["public_show_expected_back"])
    loan = make_issued_request(space, actor, [(product, 10)])
    due = datetime(2026, 11, 1, utc_hour, 30, tzinfo=dt_timezone.utc)
    HardwareRequest.objects.filter(pk=loan.pk).update(return_due_at=due, requester_name="PRIVATE-BORROWER-975")
    before = rows()
    for disabled in (False, True, False):
        if disabled:
            original = switch(space, "inventory.expected_back")
        elif "original" in locals():
            switch(space, "inventory.expected_back", original=original)
        with no_domain_writes():
            response = send(client, "GET", url(operation, space, product))
        assert response_pair(response) == (200, None)
        row = product_row(operation, response)
        assert row["expected_back_on"] == (None if disabled else due.astimezone(ZoneInfo(zone)).date())
        assert set(row) == PUBLIC_PRODUCT_FIELDS
        assert "PRIVATE-BORROWER-975" not in response.content.decode()
        assert rows() == before
