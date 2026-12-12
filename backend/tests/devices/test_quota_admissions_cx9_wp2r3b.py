"""Every discovered staff snapshot/shelf writer: zero, last, next, exact rows and one audit."""
import pytest

from apps.audit.models import AuditLog
from apps.devices.models import AdapterCommand, ShelfCheck
from apps.managed_hosting.extra_quotas import extra_used
from tests.devices.census_support_cx9_wp2r3b import rows
from tests.devices.route_world_cx11b_g3 import world
from tests.devices.test_cross_audit_creator_capacity_cx9_wp2 import allowance, request, send
from tests.devices.test_quota_writers_cx9_wp2r3b import CASES, OPERATIONS
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]
STAFF_KEYS = tuple(key for key, operations in OPERATIONS.items()
                   if all(name.startswith("devices:admin-") for name, _ in operations))


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("key", STAFF_KEYS)
def test_every_creator_has_zero_last_next_no_write_and_exact_actor_audit(key, native, settings):
    settings.MANAGED_PLANS_ENABLED = False
    assert OPERATIONS[key] == set(CASES[key])
    w = world(native)
    for operation in sorted(OPERATIONS[key]):
        prepared = request(w, CASES[key][operation])
        assert ("devices:" + prepared[1], "POST") == operation
        used = extra_used(w.space, key)
        allowance(w, key, 0)
        before = rows()
        with no_domain_writes():
            refused = send(prepared)
        assert response_pair(refused) == (409, key + "_quota_reached")
        assert rows() == before
        allowance(w, key, used + 1)
        before_ids = set(AuditLog.objects.values_list("pk", flat=True))
        admitted = send(prepared)
        assert response_pair(admitted) == (201, None), admitted.data
        assert extra_used(w.space, key) == used + 1
        action = "devices.adapter_command_queued" if key == "adapter_snapshots" else "devices.shelf_check_saved"
        delta = AuditLog.objects.exclude(pk__in=before_ids)
        assert list(delta.values_list("action", "actor_id", "makerspace_id")) == [(action, w.actor.pk, w.space.pk)]
        if key == "adapter_snapshots":
            saved = AdapterCommand.objects.get(pk=admitted.data["id"])
            assert (saved.command, saved.capability, saved.binding_id, saved.created_by_id) == (
                "snapshot", "media.snapshot", w.binding.pk, w.actor.pk)
        else:
            saved = ShelfCheck.objects.get(pk=admitted.data["id"])
            assert (saved.ok_count, saved.attention_count, saved.entries) == (1, 0, prepared[3]["entries"])
        before = rows()
        with no_domain_writes():
            refused = send(prepared)
        assert response_pair(refused) == (409, key + "_quota_reached")
        assert rows() == before
