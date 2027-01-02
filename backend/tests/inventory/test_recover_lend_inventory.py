"""RECOVER-LEND (decision 1217): quantity-math and inventory cells CITE-AUDIT left uncovered.

* /control/ adjust-quantities, scrap-needs-fix and generate-QR-assets: the rows each action REFUSES.
* admin-consumable-use x every catalogue role (EDIT_INVENTORY decides; refused roles send an invalid body so a 400
  would expose validate-before-authorize).
* admin-category-detail PATCH on a category that has products.
* public watch DELETE: a stale subscription is cleared for an in-stock item and for an item that became a consumable;
  a foreign product answers exactly like a missing one.
"""
import pytest
from django.contrib import messages
from django.contrib.messages import get_messages
from django.urls import reverse

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.inventory.models import Category, InventoryAsset, InventoryProduct
from apps.inventory.models_watch import InventoryWatch
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.test_edit_role_matrix_invflows import may_act
from tests.inventory.test_mod1b_watch_routes import client_for, world
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for as staff_client_for
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.return_helpers import make_product, make_space
from tests.test_admin_parity_actions import admin_client, make_superadmin, post_action
from apps.makerspaces.role_catalog import ROLE_CATALOG

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory]
ROLES = [pytest.param(role, id=role.slug) for role in ROLE_CATALOG]
NATIVE = pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
CHANGELIST = "admin:inventory_inventoryproduct_changelist"


def _shown(response):
    return [(m.level, str(m)) for m in get_messages(response.wsgi_request)]


def _domain_snapshot():
    result = snapshot()
    # Binding the /control/ capability can write a sampled bookkeeping row.
    audit_rows = tuple(AuditLog.objects.exclude(action="rls.capability_used").order_by("pk").values())
    result["audit.AuditLog"] = (len(audit_rows), audit_rows)
    return result


def _refused_action(action, products, **extra):
    """Post a /control/ row action; return (response, snapshot before, snapshot after). The login is made first."""
    operator = make_superadmin(f"rcl-ctl-{action}-{len(products)}-{products[0].pk}")
    client = admin_client(operator)
    before = _domain_snapshot()
    data = {"action": action, "_selected_action": [str(p.pk) for p in products], "index": "0",
            "control_confirmed": "yes", **extra}
    response = client.post(reverse(CHANGELIST), data, follow=True)
    return response, before, _domain_snapshot()


# ---- /control/ adjust quantities: refused rows --------------------------------------------------------------------
def test_adjust_quantities_refuses_an_overdraw_and_writes_nothing():
    product = make_product(make_space("rcl-adjust-overdraw"), total_quantity=3, available_quantity=3)
    response, before, after = _refused_action("adjust_quantities", [product], apply="1", delta_available="-5",
                                              delta_damaged="0", delta_lost="0", reason="Stock take")
    assert after == before
    product.refresh_from_db()
    assert (product.total_quantity, product.available_quantity) == (3, 3)
    errors = [text for level, text in _shown(response) if level == messages.ERROR]
    assert len(errors) == 1 and not [m for m in _shown(response) if m[0] == messages.SUCCESS]


def test_adjust_quantities_refuses_an_individually_tracked_item_and_more_than_one_row():
    space = make_space("rcl-adjust-individual")
    single = make_product(space, name="Serial drill", tracking_mode="individual", total_quantity=1, available_quantity=1)
    InventoryAsset.objects.create(makerspace=space, product=single, asset_tag="U-1")
    response, before, after = _refused_action("adjust_quantities", [single], apply="1", delta_available="-1",
                                              delta_damaged="0", delta_lost="0", reason="x")
    assert after == before
    assert _shown(response) == [(messages.ERROR, "Individually tracked items change through their units, not count adjustments.")]
    two = [make_product(space, name="A"), make_product(space, name="B")]
    response, before, after = _refused_action("adjust_quantities", two, apply="1", delta_available="1",
                                              delta_damaged="0", delta_lost="0", reason="x")
    assert after == before
    assert _shown(response) == [(messages.ERROR, "Select exactly one inventory product to adjust quantities.")]


# ---- /control/ scrap needs-fix: refused rows ------------------------------------------------------------------------
def test_scrap_needs_fix_refuses_an_overdraw_and_writes_nothing():
    product = make_product(make_space("rcl-scrap-overdraw"), total_quantity=1, available_quantity=0, needs_fix_quantity=1)
    response, before, after = _refused_action("scrap_needs_fix", [product], apply="1", quantity="2")
    assert after == before
    product.refresh_from_db()
    assert (product.needs_fix_quantity, product.total_quantity) == (1, 1)
    assert not AuditLog.objects.filter(action="inventory.needs_fix_scrap").exists()
    assert [level for level, _ in _shown(response)] == [messages.ERROR]


def test_scrap_needs_fix_refuses_an_individually_tracked_item_because_its_units_own_the_stock():
    space = make_space("rcl-scrap-individual")
    product = make_product(space, name="Serial saw", tracking_mode="individual", total_quantity=1, available_quantity=0,
                           needs_fix_quantity=1)
    InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="U-1")
    response, before, after = _refused_action("scrap_needs_fix", [product], apply="1", quantity="1")
    assert after == before
    assert [level for level, _ in _shown(response)] == [messages.ERROR]
    assert not AuditLog.objects.filter(action="inventory.needs_fix_scrap").exists()


# ---- /control/ generate QR assets: refused rows -----------------------------------------------------------------
def test_generate_qr_assets_refuses_a_quantity_tracked_item_and_creates_no_unit():
    product = make_product(make_space("rcl-generate-quantity"), name="Router", total_quantity=4, available_quantity=4)
    response, before, after = _refused_action("generate_qr_assets", [product], apply="1", count="2", name_prefix="R")
    assert after == before and not InventoryAsset.objects.filter(product=product).exists()
    shown = _shown(response)
    assert len(shown) == 1 and shown[0][0] == messages.ERROR and shown[0][1].startswith(f"{product.pk}: ")
    assert "Convert it to individual tracking first" in shown[0][1]
    product.refresh_from_db()
    assert (product.tracking_mode, product.total_quantity, product.available_quantity) == ("quantity", 4, 4)


# ---- consumable use x every role -----------------------------------------------------------------------------------
@NATIVE
@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_on_consumable_use(role, native):
    space = live_space(f"rcl-use-{role.slug}"[:40], MODULE_KEYS)
    item = make_product(space, name="Glue sticks", is_consumable=True, available_quantity=4, total_quantity=4, is_public=False)
    actor = staff_account(space, f"rcl-use-actor-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    url = reverse("admin-consumable-use", args=[space.pk, item.pk])
    before = snapshot()
    if may_act(role, rbac.Action.EDIT_INVENTORY):
        response = client.post(url, {"quantity": 3, "note": "class"}, format="json")
        assert response.status_code == 200, (role.slug, response.data)
        item.refresh_from_db()
        assert item.available_quantity == 1 and response.json()["remaining"] == "1"
        return
    response = client.post(url, {}, format="json")
    # The space resolves through ANY membership (a plain member included), so every caller without EDIT_INVENTORY
    # meets require_action: 403, never a 404 and never the body's 400.
    assert response.status_code == 403, (role.slug, response.data)
    assert snapshot() == before


# ---- category PATCH with products ---------------------------------------------------------------------------------
def test_renaming_a_category_that_has_products_keeps_every_product_linked():
    space = live_space("rcl-category", MODULE_KEYS)
    manager = staff_account(space, "rcl-category-im", "inventory_manager")
    category = Category.objects.create(makerspace=space, name="Electronics", slug="electronics")
    products = [make_product(space, name=f"Part {n}", category=category) for n in range(2)]
    client = staff_client_for(manager, space, False)
    audits = AuditLog.objects.count()
    response = client.patch(reverse("admin-category-detail", args=[category.pk]),
                            {"name": "Shop electronics", "slug": "shop-electronics"}, format="json")
    assert response.status_code == 200, response.data
    category.refresh_from_db()
    assert (category.name, category.slug) == ("Shop electronics", "shop-electronics")
    assert response.data["product_count"] == 2
    assert sorted(InventoryProduct.objects.filter(category=category).values_list("pk", flat=True)) == sorted(p.pk for p in products)
    assert [a for a in AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]
            if a != "notification.intent_created"] == ["category.updated"]


# ---- public watch DELETE ---------------------------------------------------------------------------------------------
BASES = pytest.mark.parametrize("base", ["/api/public", "/api/v1/public"])


def _watch_url(base, space, product):
    return f"{base}/{space.slug}/inventory/{product.pk}/watch/"


@BASES
@pytest.mark.parametrize("state", ["in_stock", "consumable"])
def test_a_stale_watch_is_cleared_for_an_item_that_is_in_stock_or_became_a_consumable(base, state):
    space, member, product = world(f"rcl-watch-{state}-{base[-6:].strip('/')}")
    InventoryWatch.objects.create(makerspace=space, product=product, user=member)
    fields = {"available_quantity": 2, "total_quantity": 2, "issued_quantity": 0}
    if state == "consumable":
        fields["is_consumable"] = True
    InventoryProduct.objects.filter(pk=product.pk).update(**fields)
    client = client_for(member)
    reply = client.delete(_watch_url(base, space, product))
    assert reply.status_code == 204
    assert not InventoryWatch.objects.filter(product=product, user=member).exists()
    assert AuditLog.objects.filter(action="inventory.watch_unsubscribed", actor=member).count() == 1
    before = snapshot()
    again = client.delete(_watch_url(base, space, product))
    assert again.status_code == 204 and snapshot() == before  # nothing left to remove, so nothing is recorded


@BASES
def test_a_foreign_product_watch_answers_exactly_like_a_missing_one_and_home_answers_204(base):
    space, member, home = world(f"rcl-watch-home-{base[-6:].strip('/')}")
    other, _other_member, foreign = world(f"rcl-watch-away-{base[-6:].strip('/')}")
    InventoryWatch.objects.create(makerspace=other, product=foreign, user=member)
    client = client_for(member)
    before = snapshot()
    through_home_slug = client.delete(_watch_url(base, space, foreign))
    missing = client.delete(f"{base}/{space.slug}/inventory/{foreign.pk + 100000}/watch/")
    assert through_home_slug.status_code == missing.status_code == 404
    assert through_home_slug.json() == missing.json()
    assert snapshot() == before and InventoryWatch.objects.filter(product=foreign).count() == 1
    assert client.delete(_watch_url(base, space, home)).status_code == 204  # the home control
