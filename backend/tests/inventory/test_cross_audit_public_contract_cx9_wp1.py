"""CX9 WP1: exact public pagination, method errors and privacy across transports."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.boxes.models import QrCode
from apps.inventory.models import Category
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.public_inventory_helpers import PUBLIC_PRODUCT_FIELDS
from tests.return_helpers import make_issued_request, make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_public_inventory]


def world(native):
    space, client, _ = object_world(native)
    space.public_site_enabled = space.public_inventory_enabled = True
    space.save(update_fields=["public_site_enabled", "public_inventory_enabled"])
    return space, client, reverse("v1:public-inventory", args=[space.slug])


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("total", [0, 1, 24, 25, 48, 49])
def test_every_page_has_exact_ids_and_navigation_links(native, total):
    space, client, url = world(native)
    ids = [make_product(space, name=f"Item {index:03d}").pk for index in range(total)]
    before = snapshot()
    pages = max(1, (total + 23) // 24)
    for page in range(1, pages + 1):
        with no_domain_writes():
            response = client.get(url, {"page": page})
        assert response_pair(response) == (200, None)
        assert response.data["count"] == total
        assert [row["id"] for row in response.data["results"]] == ids[(page - 1) * 24:page * 24]
        prefix = f"http://testserver{url}"
        assert response.data["next"] == (f"{prefix}?page={page + 1}" if page < pages else None)
        assert response.data["previous"] == (None if page == 1 else prefix if page == 2 else f"{prefix}?page={page - 1}")
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("page", [0, -1, 2, "abc", "999999999999999999999999"])
def test_bad_pages_are_exact_not_found_without_writes(native, page):
    space, client, url = world(native)
    make_product(space)
    before = snapshot()
    with no_domain_writes():
        response = client.get(url, {"page": page})
    assert response.status_code == 404
    assert response.data == {"detail": "Invalid page.", "code": "not_found"}
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_public_catalogue_writes_have_exact_method_not_allowed(native, method):
    _, client, url = world(native)
    before = snapshot()
    with no_domain_writes():
        response = getattr(client, method)(url, {"name": "Injected"}, format="json")
    assert response.status_code == 405
    assert response.data == {"detail": f'Method "{method.upper()}" not allowed.', "code": "method_not_allowed"}
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("mode", ["hidden", "status_only", "exact_count"])
def test_list_detail_and_categories_never_project_borrower_or_custody_data(native, mode):
    from apps.accounts.models import User
    space, client, url = world(native)
    actor = User.objects.get(username="sx-real-object-manager")
    category = Category.objects.create(makerspace=space, name="Meters", slug="meters")
    product = make_product(space, name="Public meter", category=category, storage_location="VAULT-PRIVATE-975",
                           public_availability_mode=mode, show_public_count=True)
    loan = make_issued_request(space, actor, [(product, 1)])
    loan.requester_name = "BORROWER-PRIVATE-975"
    loan.save(update_fields=["requester_name"])
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk,
                               payload="QR-PRIVATE-975")
    urls = [url, reverse("v1:public-inventory-detail", args=[space.slug, product.pk]),
            reverse("v1:public-inventory-categories", args=[space.slug])]
    before = snapshot()
    for index, endpoint in enumerate(urls):
        with no_domain_writes():
            response = client.get(endpoint)
            anonymous = APIClient().get(endpoint)
        assert response_pair(response) == (200, None)
        assert response_pair(anonymous) == (200, None)
        assert response.data == anonymous.data
        if index < 2:
            data = response.data["results"][0] if index == 0 else response.data
            assert set(data) == PUBLIC_PRODUCT_FIELDS
        for forbidden in ("VAULT-PRIVATE-975", "BORROWER-PRIVATE-975", qr.payload, "requester", "scan_history",
                          "evidence", "box_id", "storage_location", "borrower_history"):
            assert forbidden not in response.content.decode()
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("sort", ["name", "most_used", "popular"])
@pytest.mark.parametrize("filters", ["q", "category", "both"])
def test_filtered_sorted_pages_keep_exact_bounds_ids_and_query_navigation(native, sort, filters):
    from urllib.parse import parse_qs, urlsplit
    space, client, url = world(native)
    category = Category.objects.create(makerspace=space, name="Meters", slug="meters")
    ids = [make_product(space, name=f"Meter {index:03d}", category=category).pk for index in range(25)]
    make_product(space, name="Oscilloscope")
    make_product(space, name="Meter private", category=category, is_public=False)
    make_product(space, name="Meter archived", category=category, is_archived=True)
    query = {"sort": sort}
    if filters in {"q", "both"}:
        query["q"] = "Meter"
    if filters in {"category", "both"}:
        query["category"] = "meters"
    before = snapshot()
    for page in [1, 2]:
        with no_domain_writes():
            response = client.get(url, {**query, "page": page})
        assert response_pair(response) == (200, None)
        assert response.data["count"] == 25
        assert [row["id"] for row in response.data["results"]] == ids[(page - 1) * 24:page * 24]
        link = response.data["next" if page == 1 else "previous"]
        expected_query = {key: [value] for key, value in query.items()}
        if page == 1:
            expected_query["page"] = ["2"]
        assert (urlsplit(link).path, parse_qs(urlsplit(link).query)) == (url, expected_query)
        assert response.data["previous" if page == 1 else "next"] is None
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("slug", ["space_manager", "inventory_manager", "machine_manager", "event_manager",
    "booking_manager", "handover", "technician", "shop_manager", "fundraising", "member"])
def test_catalogue_detail_and_category_projection_are_identical_for_every_fixed_role(native, slug):
    from tests.fixed_roles.helpers import staff_account
    from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
    space, _, url = world(native)
    actor = staff_account(space, "wp1-public-role", slug)
    client = role_client(actor, space, native, slug == "member")
    category = Category.objects.create(makerspace=space, name="Meters", slug="meters")
    product = make_product(space, category=category, storage_location="PRIVATE-CUSTODY")
    before = snapshot()
    for endpoint in [url, reverse("v1:public-inventory-detail", args=[space.slug, product.pk]),
                     reverse("v1:public-inventory-categories", args=[space.slug])]:
        with no_domain_writes():
            response, anonymous = client.get(endpoint), APIClient().get(endpoint)
        assert response_pair(response) == (200, None)
        assert response_pair(anonymous) == (200, None)
        assert response.data == anonymous.data
        assert "PRIVATE-CUSTODY" not in response.content.decode()
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("query,found", [("Meter" + " " * 195, True),
    ("Meter" + " " * 195 + "x", True), ("Me\x00ter", True), ("z" * 201, False)])
def test_public_search_truncates_at_200_and_removes_nul_without_storage_inference(native, query, found):
    space, client, url = world(native)
    product = make_product(space, name="Meter", storage_location="PRIVATE-SEARCH-LOCATION")
    before = snapshot()
    for term, ids in [(query, [product.pk] if found else []), ("PRIVATE-SEARCH-LOCATION", [])]:
        with no_domain_writes():
            response = client.get(url, {"q": term})
        assert response_pair(response) == (200, None)
        assert (response.data["count"], [row["id"] for row in response.data["results"]]) == (len(ids), ids)
    assert snapshot() == before
