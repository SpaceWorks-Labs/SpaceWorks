"""Core product resolver x role census and Inventory master restoration."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.makerspaces.role_catalog import ROLE_CATALOG
from apps.operations.models import InventoryAdjustment
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.modules.switch_matrix_object_helpers import object_world, response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.census_support_cx9_wp1r3a import assert_cases, audit_delta, operations
from tests.operations.route_support_cx11b_g4 import cycle, send, snapshot
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory]
LIVE = operations("apps.admin_api.views_inventory_products")
CASES = {("admin-inventory", "GET"), ("admin-inventory", "POST"),
         ("admin-inventory-detail", "GET"), ("admin-inventory-detail", "PATCH"),
         ("admin-inventory-adjust-quantity", "POST")}
ACTIONS = {("admin-inventory", "POST"): "inventory.created",
           ("admin-inventory-detail", "PATCH"): "inventory.updated",
           ("admin-inventory-adjust-quantity", "POST"): "inventory.quantity_adjusted"}


def command(name, method, space, product):
    url = reverse(name, args=[space.pk if name == "admin-inventory" else product.pk])
    body = {}
    if method == "POST" and name == "admin-inventory":
        body = {"name": "Created 工具", "total_quantity": 2, "available_quantity": 2}
    elif method == "PATCH":
        body = {"description": "Updated 工具"}
    elif method == "POST":
        body = {"delta_available": -1, "reason": "Count 工具"}
    return url, body


def check(name, method, response, space, product):
    if (name, method) == ("admin-inventory", "POST"):
        stored = InventoryProduct.objects.get(pk=response.data["id"])
        assert (stored.name, stored.makerspace_id, stored.total_quantity, stored.available_quantity) == ("Created 工具", space.pk, 2, 2)
        assert InventoryProduct.objects.filter(makerspace=space).count() == 2
    elif (name, method) == ("admin-inventory", "GET"):
        assert [row["id"] for row in response.data["results"]] == [product.pk]
    else:
        stored = InventoryProduct.objects.get(pk=product.pk)
        assert response.data["id"] == product.pk
        if method == "PATCH":
            assert (stored.description, response.data["description"]) == ("Updated 工具", "Updated 工具")
            assert (stored.available_quantity, stored.total_quantity) == (10, 10)
        elif method == "POST":
            assert (stored.available_quantity, stored.total_quantity) == (9, 9)
            receipt = InventoryAdjustment.objects.get(product=stored)
            assert (receipt.delta_available, receipt.delta_damaged, receipt.delta_lost, receipt.reason) == (-1, 0, 0, "Count 工具")
        else:
            assert (response.data["available_quantity"], response.data["total_quantity"]) == (10, 10)


def test_product_handler_resolver_census_has_a_case_for_every_live_method():
    assert_cases(LIVE, CASES)
    assert set(ACTIONS) == {operation for operation in LIVE if operation[1] != "GET"}


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_core_product_method_for_every_registered_role(native):
    assert_cases(LIVE, CASES)
    space, _, _ = object_world(native)
    product = make_product(space)
    for role in ROLE_CATALOG:
        actor = staff_account(space, "r3a-product-" + role.slug, role.slug)
        client = role_client(actor, space, native, role.slug == "member")
        for name, method in LIVE:
            with rolled_back():
                url, body = command(name, method, space, product)
                allowed = role.slug in {"space_manager", "inventory_manager"} or role.slug == "handover" and method == "GET"
                before, audits = snapshot(), AuditLog.objects.count()
                if not allowed:
                    with no_domain_writes():
                        response = send(client, method, url, body)
                    # 593(1)/733/744 (reviewed): staff with standing but without EDIT_INVENTORY get 403 on the
                    # object writes; a web member has no staff standing and keeps the concealing 404.
                    staff_write = method != "GET" and name != "admin-inventory" and role.slug != "member"
                    forbidden = name == "admin-inventory" or native and role.slug == "member" or staff_write or (
                        role.slug == "handover" and name == "admin-inventory-adjust-quantity")
                    assert response_pair(response) == ((403, "permission_denied") if forbidden else (404, "not_found"))
                    assert snapshot() == before
                    continue
                response = send(client, method, url, body)
                assert response_pair(response) == (201 if (name, method) == ("admin-inventory", "POST") else 200, None)
                check(name, method, response, space, product)
                assert audit_delta(audits) == ([ACTIONS[(name, method)]] if (name, method) in ACTIONS else [])
                if method == "GET":
                    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_core_product_method_master_off_keeps_same_product_then_restores(native):
    assert_cases(LIVE, CASES)
    space, client, _ = object_world(native)
    product = make_product(space)
    for name, method in LIVE:
        with rolled_back():
            url, body = command(name, method, space, product)
            cycle(space, "loans.enabled", lambda: send(client, method, url, body),
                  lambda response: check(name, method, response, space, product),
                  on=(201 if (name, method) == ("admin-inventory", "POST") else 200, None),
                  refusal_key="public_inventory", audit=(ACTIONS[(name, method)],) if (name, method) in ACTIONS else ())
