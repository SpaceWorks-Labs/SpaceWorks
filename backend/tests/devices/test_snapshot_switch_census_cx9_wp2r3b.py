"""Both discovered snapshot command writers retain the SAME watch across every independent dependency."""
import pytest
from django.core.cache import cache

from apps.audit.models import AuditLog
from apps.devices.adapters.registry import CAPABILITIES
from apps.devices.integration_access import FEATURE_KEY, REQUIRED_MODULES
from apps.devices.models import AdapterCommand
from tests.devices.census_support_cx9_wp2r3b import rows
from tests.devices.route_world_cx11b_g3 import world
from tests.devices.test_cross_audit_creator_capacity_cx9_wp2 import request, send
from tests.devices.test_quota_writers_cx9_wp2r3b import CASES, OPERATIONS
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]
KEY = "adapter_snapshots"
SWITCHES = (*REQUIRED_MODULES, FEATURE_KEY, CAPABILITIES["media.snapshot"].switch)
assert len(OPERATIONS[KEY]) * len(SWITCHES) * 2 <= 150


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("switch", SWITCHES)
def test_every_snapshot_writer_refuses_off_then_queues_exactly_once_after_restoring(switch, native):
    assert OPERATIONS[KEY] == set(CASES[KEY])
    w = world(native)
    for operation in sorted(OPERATIONS[KEY]):
        prepared = request(w, CASES[KEY][operation])
        expected_params = prepared[3].get("params", {"watch_id": str(prepared[2][0])})
        field = "enabled_features" if "." in switch else "enabled_modules"
        original = list(getattr(w.space, field))
        setattr(w.space, field, [value for value in original if value != switch])
        w.space.save(update_fields=[field])
        cache.clear()
        before = rows()
        with no_domain_writes():
            refused = send(prepared)
        assert response_pair(refused) == (404, "feature_disabled" if "." in switch else "module_disabled"), refused.data
        assert rows() == before
        setattr(w.space, field, original)
        w.space.save(update_fields=[field])
        cache.clear()
        audits = set(AuditLog.objects.values_list("pk", flat=True))
        response = send(prepared)
        assert response_pair(response) == (201, None)
        row = AdapterCommand.objects.get(pk=response.data["id"])
        assert (row.binding_id, row.command, row.capability, row.params) == (
            w.binding.pk, "snapshot", "media.snapshot", expected_params)
        assert list(AuditLog.objects.exclude(pk__in=audits).values_list("action", "actor_id")) == [
            ("devices.adapter_command_queued", w.actor.pk)]
        after = rows()
        setattr(w.space, field, [value for value in original if value != switch])
        w.space.save(update_fields=[field])
        cache.clear()
        with no_domain_writes():
            refused = send(prepared)
        assert response_pair(refused) == (404, "feature_disabled" if "." in switch else "module_disabled")
        assert rows() == after
        setattr(w.space, field, original)
        w.space.save(update_fields=[field])
        cache.clear()
        assert rows() == after
