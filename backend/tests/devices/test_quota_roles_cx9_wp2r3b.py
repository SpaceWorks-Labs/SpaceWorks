"""Every fixed role on every discovered snapshot/shelf admission; signed telemetry has no account-role grant."""
import pytest

from apps.audit.models import AuditLog
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.devices.census_support_cx9_wp2r3b import rows
from tests.devices.route_world_cx11b_g3 import world
from tests.devices.test_cross_audit_creator_capacity_cx9_wp2 import request, send
from tests.devices.test_quota_writers_cx9_wp2r3b import CASES, OPERATIONS
from tests.fixed_roles.helpers import staff_account
from tests.machines.route_support_cx11b_g2 import personal
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]
STAFF_KEYS = tuple(key for key, operations in OPERATIONS.items()
                   if all(name.startswith("devices:admin-") for name, _ in operations))
assert sum(len(OPERATIONS[key]) for key in STAFF_KEYS) * len(ROLE_CATALOG) * 2 <= 150


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ROLE_CATALOG, ids=lambda role: role.slug)
def test_every_fixed_role_has_exact_creator_permission_and_foreign_tenant_concealment(role, native):
    w = world(native)
    actor = staff_account(w.space, "r3b-role-" + role.slug, role.slug)
    caller = personal(actor, w.space, native) if role.slug == "member" else client_for(actor, w.space, native)
    for key in STAFF_KEYS:
        for operation in sorted(OPERATIONS[key]):
            prepared = request(w, CASES[key][operation])
            allowed = role.slug in ({"space_manager", "inventory_manager"} if key == "shelf_checks_monthly"
                                    else {"space_manager"})
            audits = set(AuditLog.objects.values_list("pk", flat=True))
            before = rows()
            if allowed:
                response = send((caller, *prepared[1:]))
                assert response_pair(response) == (201, None)
                action = "devices.shelf_check_saved" if key == "shelf_checks_monthly" else "devices.adapter_command_queued"
                assert list(AuditLog.objects.exclude(pk__in=audits).values_list("action", "actor_id")) == [(action, actor.pk)]
            else:
                with no_domain_writes():
                    response = send((caller, *prepared[1:]))
                # 593(1): an actor with standing in the device's own space but without the action is refused 403
                # (gate_local_action); only foreign/no-standing actors keep the 404 concealment (checked below).
                # 733 (object-level only): a community member on the web gets the 404 a missing id gets where the route
                # resolves an object; the shelf-check create route has no object lookup, so it is a route-level 403 (481).
                object_route = key != "shelf_checks_monthly"
                expected = (404, "not_found") if role.slug == "member" and not native and object_route else (403, "permission_denied")
                assert response_pair(response) == expected, (operation, role.slug, response.data)
                assert rows() == before
            before = rows()
            with no_domain_writes():
                response = send((w.foreign, *prepared[1:]))
            assert response_pair(response) == ((403, "permission_denied") if native else (404, "not_found"))
            assert rows() == before
