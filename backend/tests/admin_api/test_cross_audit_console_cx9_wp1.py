"""CX9 WP1: console creation authority is independent of Handover-only duties."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.operations.models import QrPrintBatch
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import ROLES, role_client
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import cycle, outsider, send, snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_staff_admin,
              pytest.mark.area_qr_print_batches]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("slug", ROLES)
@pytest.mark.parametrize("kind", ["product", "batch"])
def test_console_creation_exactly_admits_inventory_roles_and_refuses_other_roles(native, slug, kind):
    space, _, _ = object_world(native)
    actor = staff_account(space, "wp1-console-actor", slug)
    client = role_client(actor, space, native, slug == "member")
    if kind == "product":
        url, body = reverse("admin-inventory", args=[space.pk]), {
            "name": "Console meter", "total_quantity": 2, "available_quantity": 2}
        action = "inventory.created"
    else:
        url, body = reverse("qr-print-batches", args=[space.pk]), {"title": "Console labels"}
        action = "qr_print_batch.created"
    before, baseline = snapshot(), AuditLog.objects.count()
    if slug not in {"space_manager", "inventory_manager"}:
        with no_domain_writes():
            response = send(client, "POST", url, body)
        # Decision 733: a member has no staff standing, so the batch route does not say that it exists.
        hidden = kind == "batch" and slug == "member" and not native
        assert response_pair(response) == ((404, "not_found") if hidden else (403, "permission_denied"))
        assert snapshot() == before
        return
    response = send(client, "POST", url, body)
    assert response_pair(response) == (201, None)
    if kind == "product":
        product = InventoryProduct.objects.get(pk=response.data["id"])
        assert (product.name, product.total_quantity, product.available_quantity) == ("Console meter", 2, 2)
    else:
        assert QrPrintBatch.objects.get(pk=response.data["id"]).title == "Console labels"
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[baseline:]) == [action]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("key", ["staff_admin", "public_inventory", "loans.enabled"])
def test_console_product_creator_restores_exact_stock_after_each_surface_gate(native, key):
    space, client, _ = object_world(native)
    url = reverse("admin-inventory", args=[space.pk])
    body = {"name": "Restored console meter", "total_quantity": 2, "available_quantity": 2}
    def check(response):
        product = InventoryProduct.objects.get(pk=response.data["id"])
        assert (product.name, product.total_quantity, product.available_quantity) == (body["name"], 2, 2)
        assert InventoryProduct.objects.filter(makerspace=space).count() == 1
    foreign = outsider(native)
    cycle(space, key, lambda: send(client, "POST", url, body), check, on=(201, None),
        # loans.enabled requires staff_admin; its effective off state hides the
        # public_inventory surface checked before serializer.save (D254).
        refusal_key="public_inventory", audit=("inventory.created",),
        foreign=lambda: send(foreign, "POST", url, body), foreign_native=native)
