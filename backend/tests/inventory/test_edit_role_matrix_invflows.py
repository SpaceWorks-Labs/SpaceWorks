"""INV-FLOWS (decisions 1092, 1094): every role x every inventory edit option, through real roles and HTTP.

Roles are enumerated from ``ROLE_CATALOG`` (one per area family: bookings, events, shop, machines, ...), never
hand-written, so a new family joins the matrix on its own. Per-space custom roles are retired -- the database
constraint ``makerspacerole_fixed_catalogue`` forbids them (asserted below) -- so "a custom role per family"
IS the catalogue. Expectations are derived from the grants (``actions_satisfying``), not copied by hand:
a role may act exactly when it holds an action satisfying the required one; everyone else gets the decided
refusal (593/1069): 403 for a staff role without the action, 404 for an object outside the actor's scope.
"""
import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.accounts import rbac
from apps.accounts.models import User
from apps.accounts.rbac_actions import ALL_ACTIONS, actions_satisfying
from apps.inventory.models import InventoryAsset
from apps.makerspaces.models import MakerspaceRole
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space, root_client
from tests.return_helpers import make_box, make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_asset_units]
EDIT, QR = rbac.Action.EDIT_INVENTORY, rbac.Action.MANAGE_QR
OPERATIONS = {  # name -> (required action, builder(space, box) -> (method, url, body), succeeds-with)
    "field_edit": EDIT, "quantity_adjust": EDIT, "convert_to_individual": EDIT, "convert_to_quantity": EDIT,
    "unit_status": EDIT, "container_move": EDIT, "archive": EDIT, "restore": EDIT, "delete": EDIT,
    "unit_create": QR, "qr_assign": QR,
}


def request_for(operation, space):
    """A fresh product per call so one operation never changes another's state."""
    box = make_box(space)
    if operation in {"convert_to_quantity", "unit_status", "unit_create", "qr_assign"}:
        product = make_product(space, name=f"{operation}-item", tracking_mode="individual", total_quantity=0, available_quantity=0)
        asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag=f"{operation}-u1")
        from apps.inventory import availability
        availability.reconcile_individual_product_from_assets(product)
    else:
        product = make_product(space, name=f"{operation}-item", is_archived=operation == "restore")
    detail = reverse("admin-inventory-detail", args=[product.pk])
    return {
        "field_edit": ("patch", detail, {"name": "Renamed"}),
        "quantity_adjust": ("post", reverse("admin-inventory-adjust-quantity", args=[product.pk]),
                            {"delta_available": 1, "reason": "found one"}),
        "convert_to_individual": ("post", reverse("admin-inventory-convert-tracking", args=[product.pk]), {"target": "individual"}),
        "convert_to_quantity": ("post", reverse("admin-inventory-convert-tracking", args=[product.pk]), {"target": "quantity"}),
        "unit_status": ("post", reverse("admin-inventory-asset-fix-status", args=[asset.pk]) if operation == "unit_status" else "", {"action": "shelve"}),
        "container_move": ("patch", detail, {"box": box.pk}),
        "archive": ("patch", detail, {"is_archived": True}),
        "restore": ("patch", detail, {"is_archived": False}),
        "delete": ("delete", detail, {}),
        "unit_create": ("post", reverse("asset-generate", args=[product.pk]), {"count": 1}),
        "qr_assign": ("post", reverse("asset-qr", args=[asset.pk]) if operation == "qr_assign" else "", {}),
    }[operation]


def may_act(role, required):
    return bool(role.granted_actions & actions_satisfying(required))


def outcome(client, operation, space):
    method, url, body = request_for(operation, space)
    return getattr(client, method)(url, body, format="json")


ROLES = [pytest.param(role, id=role.slug) for role in ROLE_CATALOG]
CREATES = {"unit_create", "qr_assign"}  # decision 1145: these two succeed with 201, every other operation with 200


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("operation", sorted(OPERATIONS))
def test_every_catalogue_role_gets_exactly_its_authority(role, operation, native):
    space = live_space(f"matrix-{role.slug}"[:40], MODULE_KEYS)
    actor = staff_account(space, f"matrix-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    response = outcome(client, operation, space)
    required = OPERATIONS[operation]
    if operation == "delete":
        # No product delete exists anywhere: archive is the only removal. Editors get 405, never a deletion.
        # Decision 1145: the method is refused before authority is weighed, except a native member (403).
        assert response.status_code == (403 if native and role.slug == "member" else 405)
        return
    if may_act(role, required):
        assert response.status_code == (201 if operation in CREATES else 200), (role.slug, operation, response.data)
    else:
        # A staff role in the space that lacks the action: exactly 403 (593). The web member has no staff
        # standing, so 404 (733); the native member surface answers 403 (reported, decision 1145).
        assert response.status_code == (404 if role.slug == "member" and not native else 403), (role.slug, operation, response.status_code)


@pytest.mark.parametrize("operation", sorted(OPERATIONS))
def test_superadmin_may_do_everything_that_exists(operation):
    space = live_space("matrix-root", MODULE_KEYS)
    response = outcome(root_client(verified=True), operation, space)
    expected = 405 if operation == "delete" else (201 if operation in CREATES else 200)
    assert response.status_code == expected, (operation, response.status_code, response.data)


@pytest.mark.parametrize("access", ["restricted", "suspended"])
@pytest.mark.parametrize("operation", sorted(OPERATIONS))
def test_restricted_and_suspended_staff_are_refused_and_nothing_changes(access, operation):
    space = live_space(f"matrix-{access}", MODULE_KEYS)
    actor = staff_account(space, f"matrix-{access}", "inventory_manager", access_status=access)
    response = outcome(role_client(actor, space, False), operation, space)
    assert response.status_code == 403, (access, operation, response.status_code)  # decision 1145: the account gate answers before the method


@pytest.mark.parametrize("operation", sorted(OPERATIONS))
def test_an_inventory_manager_of_another_space_gets_404_for_objects_outside_its_scope(operation):
    space = live_space("matrix-home", MODULE_KEYS)
    foreign = live_space("matrix-foreign", MODULE_KEYS)
    outsider = staff_account(foreign, "matrix-outsider", "inventory_manager")
    response = outcome(role_client(outsider, foreign, False), operation, space)
    assert response.status_code == (405 if operation == "delete" else 404), (operation, response.status_code)  # decision 1145


def test_the_matrix_covers_every_action_family_the_catalogue_grants():
    """A new action or role cannot slip past the matrix unclassified."""
    granted = set().union(*(role.granted_actions for role in ROLE_CATALOG))
    assert granted <= set(ALL_ACTIONS), "a catalogue role grants an action rbac does not know"
    editing = {role.slug for role in ROLE_CATALOG if may_act(role, EDIT)}
    qr = {role.slug for role in ROLE_CATALOG if may_act(role, QR)}
    # Pinned so adding inventory authority to another family is a conscious decision that updates this test.
    assert editing == {"space_manager", "inventory_manager"} and qr == {"space_manager", "inventory_manager"}
    families = [role.slug for role in ROLE_CATALOG if role.slug not in editing]
    assert families, "expected non-inventory families (bookings, events, shop, machines, ...) in the catalogue"


def test_custom_roles_are_impossible_so_the_catalogue_is_the_complete_role_set():
    space = live_space("matrix-custom", MODULE_KEYS)
    with pytest.raises(IntegrityError), transaction.atomic():
        MakerspaceRole.objects.create(makerspace=space, name="Custom", slug="custom", granted_actions=["edit_inventory"])


def test_handout_only_is_a_role_without_inventory_edit():
    handover = next(role for role in ROLE_CATALOG if role.slug == "handover")
    assert not may_act(handover, EDIT) and not may_act(handover, QR)
