"""R05: exact successful writes, durable bypass attribution and restoration."""
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.space_controls.errors import SpaceReadOnly, SpaceSuspended
from apps.space_controls.models import SpaceControlState
from apps.space_controls.superadmin_bypass import Bypass, confirm, scope
from apps.space_controls.write_policy import enforcing_read_only, fanout_context
from apps.tenant_migration.gate_runtime import tenant_write
from tests.return_helpers import make_space
from tests.r2_superadmin_local.helpers import REASON, control, manager, superadmin
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]


@pytest.mark.parametrize("state", ["read_only", "suspended"])
def test_live_superadmin_creates_exact_product_once_and_lift_restores_staff(state):
    space = make_space("wp6-write-policy")
    root, staff = superadmin(), manager(space)
    action = "read-only" if state == "read_only" else "suspend"
    response = control(root, space, action, {"reason": REASON})
    assert response.status_code == 200
    url = reverse("admin-inventory", args=[space.pk])
    body = {"name": "WP6 retained tool", "total_quantity": 1, "available_quantity": 1}
    client = bearer_client(staff, recent=True)
    audits = AuditLog.objects.count()
    refused = client.post(url, body, format="json")
    assert (refused.status_code, refused.json()["code"]) == (423, "space_" + state)
    assert InventoryProduct.objects.filter(makerspace=space).count() == 0
    assert AuditLog.objects.count() == audits
    before = AuditLog.objects.filter(action="space_control.superadmin_bypass", makerspace=space).count()
    accepted = bearer_client(root, recent=True).post(url, body, format="json")
    assert accepted.status_code == 201, accepted.data
    product = InventoryProduct.objects.get(makerspace=space)
    assert accepted.data["id"] == product.pk
    assert (product.name, product.total_quantity, product.available_quantity) == (body["name"], 1, 1)
    bypasses = AuditLog.objects.filter(action="space_control.superadmin_bypass", makerspace=space)
    assert bypasses.count() == before + 1
    assert (bypasses.latest("pk").actor_id, bypasses.latest("pk").meta) == (
        root.pk, {"bypass_space_control": state, "path": "admin-inventory"})
    created = AuditLog.objects.filter(action="inventory.created", makerspace=space)
    assert list(created.values_list("actor_id", "target_id")) == [(root.pk, str(product.pk))]
    lifted = control(root, space, "read-only/lift" if state == "read_only" else "unsuspend")
    assert (lifted.status_code, lifted.json()["state"]) == (200, "active")
    after_lift = bypasses.count()
    restored = client.post(url, {**body, "name": "Staff restored"}, format="json")
    assert restored.status_code == 201, restored.data
    assert list(InventoryProduct.objects.filter(makerspace=space).order_by("pk")
        .values_list("name", "total_quantity", "available_quantity")) == [
            (body["name"], 1, 1), ("Staff restored", 1, 1)]
    assert bypasses.count() == after_lift
    assert created.count() == 2
    assert created.get(target_id=str(restored.data["id"])).actor_id == staff.pk


@pytest.mark.parametrize("phase", ["dispatched", "revoked"])
def test_unconfirmed_bypass_refuses_without_an_audit_or_domain_write(phase):
    space = make_space("wp6-no-bypass")
    SpaceControlState.objects.create(makerspace=space, read_only_at=timezone.now(),
        read_only_source=SpaceControlState.ReadOnlySource.MANUAL)
    before = AuditLog.objects.count()
    with scope(Bypass(label="wp6", phase=phase)), enforcing_read_only():
        with pytest.raises(SpaceReadOnly) as error:
            with tenant_write(space.pk):
                pytest.fail("An unconfirmed bypass entered the write boundary")
    assert error.value.code == "space_read_only"
    assert AuditLog.objects.count() == before


@pytest.mark.parametrize("state,error_type,code", [
    ("read_only", SpaceReadOnly, "space_read_only"),
    ("suspended", SpaceSuspended, "space_suspended"),
])
def test_revoked_root_is_rechecked_and_settlement_keeps_its_narrow_permit(state, error_type, code):
    from apps.makerspaces.models import Makerspace
    space, root = make_space("wp6-revoked-root"), superadmin()
    if state == "read_only":
        SpaceControlState.objects.create(makerspace=space, read_only_at=timezone.now(),
            read_only_source=SpaceControlState.ReadOnlySource.MANUAL)
    else:
        Makerspace.objects.filter(pk=space.pk).update(lifecycle_state="suspended")
    root.is_active = False
    root.save(update_fields=["is_active"])
    baseline = AuditLog.objects.count()
    with scope(Bypass(label="wp6")) as bypass, enforcing_read_only():
        confirm(root)
        assert bypass.phase == "revoked"
        with pytest.raises(error_type) as error:
            with tenant_write(space.pk):
                pytest.fail("A revoked root acquired write authority")
        assert error.value.code == code
    with fanout_context("gateway_poll"), enforcing_read_only(), tenant_write(space.pk):
        pass
    assert AuditLog.objects.count() == baseline
