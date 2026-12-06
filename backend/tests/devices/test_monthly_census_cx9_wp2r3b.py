"""The monthly snapshot/shelf counters include the exact UTC boundary and never share another tenant's rows."""
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.devices.models import AdapterBinding, AdapterCommand, ShelfCheck
from apps.managed_hosting.extra_quota_counters import COUNTERS, month_start
from tests.devices.route_world_cx11b_g3 import world
from tests.devices.test_quota_writers_cx9_wp2r3b import DESTINATIONS
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]
MONTHLY = {key: COUNTERS[key] for key in DESTINATIONS if key in {"adapter_snapshots", "shelf_checks_monthly"}}


@pytest.mark.parametrize("key", sorted(MONTHLY))
def test_every_assigned_monthly_counter_is_tenant_scoped_and_inclusive_at_utc_month_start(key):
    w = world(False)
    w.space.timezone = "Pacific/Kiritimati"
    w.space.save(update_fields=["timezone"])
    foreign = adapter_case("r3b-foreign-month")
    other = foreign["space"]
    start = month_start()
    assert start.utcoffset() == timedelta(0) and (start.day, start.hour, start.minute, start.second) == (1, 0, 0, 0)
    for offset in (-1, 0, 1):
        at = start + timedelta(microseconds=offset)
        if key == "adapter_snapshots":
            AdapterCommand.objects.create(makerspace=w.space, device=w.device, binding=w.binding,
                device_key_version=w.device.key_version, capability="media.snapshot", command="snapshot", params={},
                created_at=at, expires_at=timezone.now() + timedelta(minutes=5), status="expired")
        else:
            ShelfCheck.objects.create(makerspace=w.space, checked_by=w.actor, scope_label="boundary", created_at=at)
    if key == "adapter_snapshots":
        # A non-snapshot command is not charged even in the same tenant and UTC month.
        AdapterCommand.objects.create(makerspace=w.space, device=w.device, binding=w.binding,
            device_key_version=w.device.key_version, capability="control", command="pause", params={},
            created_at=start, expires_at=timezone.now() + timedelta(minutes=5))
        AdapterCommand.objects.create(makerspace=other, device=foreign["device"],
            binding=AdapterBinding.objects.get(pk=foreign["binding_id"]), device_key_version=1,
            capability="media.snapshot", command="snapshot", params={}, created_at=start,
            expires_at=timezone.now() + timedelta(minutes=5))
    else:
        ShelfCheck.objects.create(makerspace=other, scope_label="foreign", created_at=start)
    cache.clear()
    assert MONTHLY[key](w.space) == 2
    assert MONTHLY[key](other) == 1
    # Reading counters cannot renew a month, mutate retained cancelled/expired rows, or emit an audit.
    from tests.devices.census_support_cx9_wp2r3b import rows
    before = rows()
    assert MONTHLY[key](w.space) == 2
    assert rows() == before
