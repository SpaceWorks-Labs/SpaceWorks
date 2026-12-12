"""GAP-LEND2 (decisions 1150/1169): move a received printing purchase into printing assets x every ToBuyItem status,
and every catalogue role. Only a RECEIVED, not-yet-moved printing item moves; everything else is a 400 on `status`
(or `detail` once moved) and writes nothing. Authority is checked before the body: a refused role posts an empty body.
"""
import pytest

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.machines.models import Machine, MachineType
from apps.makerspaces.role_catalog import ROLE_CATALOG
from apps.procurement.models import ToBuyItem
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.test_edit_role_matrix_invflows import may_act
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = pytest.mark.django_db
BODY = {"target": "printer", "name": "Prusa MK4", "model": "MK4", "status": "active"}
ROLES = [pytest.param(role, id=role.slug) for role in ROLE_CATALOG]


def printing_item(space, status="received", **extra):
    return ToBuyItem.objects.create(makerspace=space, kind="printing", name="Printer", quantity=1, status=status, **extra)


def url(item):
    return f"/api/v1/procurement/to-buy/{item.pk}/move-to-printing"


def audit_actions(since):
    return [a for a in AuditLog.objects.order_by("pk").values_list("action", flat=True)[since:]
            if a != "notification.intent_created"]


@pytest.mark.parametrize("status", ToBuyItem.Status.values)
def test_only_a_received_item_moves_into_printing_assets_and_every_other_status_writes_nothing(status):
    space = live_space(f"gl2-print-{status}", MODULE_KEYS)
    manager = staff_account(space, f"gl2-print-mgr-{status}", "space_manager")
    item = printing_item(space, status)
    audits, machines = AuditLog.objects.count(), Machine.objects.count()
    response = client_for(manager, space, False).post(url(item), BODY, format="json")
    item.refresh_from_db()
    if status == "received":
        assert response.status_code == 200, response.data
        assert item.moved_to_inventory_at is not None and item.resulting_machine_id == response.data["resulting_machine"]
        assert Machine.objects.get(pk=item.resulting_machine_id).makerspace_id == space.pk
        assert audit_actions(audits) == ["procurement.moved_to_printing"]
        return
    assert response.status_code == 400 and set(response.data) == {"status"}, response.data
    assert (item.status, item.moved_to_inventory_at, item.resulting_machine_id) == (status, None, None)
    assert (AuditLog.objects.count(), Machine.objects.count()) == (audits, machines)


def test_a_received_item_that_was_already_moved_cannot_be_moved_twice():
    space = live_space("gl2-print-twice", MODULE_KEYS)
    manager = staff_account(space, "gl2-print-twice-mgr", "space_manager")
    item = printing_item(space)
    client = client_for(manager, space, False)
    assert client.post(url(item), BODY, format="json").status_code == 200
    machines = Machine.objects.count()
    again = client.post(url(item), BODY, format="json")
    assert again.status_code == 400 and again.data["code"] == "invalid", again.data
    assert str(again.data["detail"]) == "Already moved to inventory."
    assert Machine.objects.count() == machines


def test_a_hardware_item_cannot_be_moved_into_printing():
    space = live_space("gl2-print-kind", MODULE_KEYS)
    manager = staff_account(space, "gl2-print-kind-mgr", "space_manager")
    item = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Drill", quantity=1, status="received")
    response = client_for(manager, space, False).post(url(item), BODY, format="json")
    assert response.status_code == 400 and set(response.data) == {"kind"}, response.data
    assert ToBuyItem.objects.get(pk=item.pk).moved_to_inventory_at is None


def printer_type():
    return MachineType.objects.get(makerspace=None, slug="3d_printer")


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_to_move_a_printing_purchase(role, native):
    """A machine role is scoped to machine types, so it is linked to the item's type here (the scope has its own test)."""
    space = live_space(f"gl2-printrole-{role.slug}"[:40], MODULE_KEYS)
    scoped = role.slug == "machine_manager"
    actor = staff_account(space, f"gl2-printrole-act-{role.slug}"[:40], role.slug,
                          machine_types=[printer_type()] if scoped else ())
    client = role_client(actor, space, native, role.slug == "member")
    item = printing_item(space, machine_type=printer_type() if scoped else None)
    allowed = may_act(role, rbac.Action.MANAGE_PRINTING)
    audits = AuditLog.objects.count()
    response = client.post(url(item), BODY if allowed else {}, format="json")
    item.refresh_from_db()
    if allowed:
        assert response.status_code == 200, response.data
        return
    # A hardware-stream holder (it can see the list) whose reach misses this printing row keeps the scope's 404
    # (refuse_without_stream docstring, 593/1069); other staff are a plain 403; a plain web member 404, a native member 403.
    holds_a_stream = may_act(role, rbac.Action.EDIT_INVENTORY)
    expected = 404 if holds_a_stream or (role.slug == "member" and not native) else 403
    assert response.status_code == expected, (role.slug, response.data)
    assert item.moved_to_inventory_at is None and AuditLog.objects.count() == audits


def test_a_machine_role_scoped_to_another_type_cannot_move_a_printing_purchase():
    space = live_space("gl2-print-scope", MODULE_KEYS)
    laser = MachineType.objects.get(makerspace=None, slug="laser_cutter")
    actor = staff_account(space, "gl2-print-scope-mgr", "machine_manager", machine_types=[laser])
    item = printing_item(space, machine_type=printer_type())
    audits = AuditLog.objects.count()
    response = client_for(actor, space, False).post(url(item), BODY, format="json")
    assert response.status_code == 404, response.data
    assert ToBuyItem.objects.get(pk=item.pk).moved_to_inventory_at is None and AuditLog.objects.count() == audits
