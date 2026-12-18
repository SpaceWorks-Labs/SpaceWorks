"""Capacity and retention checks at the five calendar boundaries."""
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def adapter_bytes(invoke, case, patch):
    from apps.devices import services_adapter_recording
    from apps.managed_hosting import extra_quotas

    space, end = case.space(), case.bounds[1]
    patch.setattr(extra_quotas, "quota_limit", lambda target, name: 100)
    patch.setattr(services_adapter_recording, "adapter_media_bytes", lambda target: 80)
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        assert invoke(space, 20) is None
        with pytest.raises(extra_quotas.ExtraQuotaReached) as refused:
            invoke(space, 21)
        assert (refused.value.status_code, refused.value.detail["code"]) == (409, "adapter_media_bytes_quota_reached")


def reactivate_device(invoke, case, patch):
    from apps.devices import adapter_access
    from apps.managed_hosting import extra_quotas

    space, end = case.space(), case.bounds[1]
    require = Mock()
    patch.setattr(adapter_access, "require_adapters", require)
    patch.setattr(extra_quotas, "quota_limit", lambda target, name: {"devices": 10, "adapter_bridges": 5}[name])
    patch.setattr(extra_quotas, "extra_used", lambda target, name: {"devices": 8, "adapter_bridges": 5}[name])
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        require.reset_mock()
        assert invoke(space, NS(kind="kiosk")) is None
        require.assert_not_called()
        with pytest.raises(extra_quotas.ExtraQuotaReached) as refused:
            invoke(space, NS(kind="adapter"))
        assert (refused.value.status_code, refused.value.detail["code"]) == (409, "adapter_bridges_quota_reached")
        require.assert_called_once_with(space.pk)


def retention_spaces(invoke, case, patch):
    from apps.makerspaces.models import Makerspace

    end = case.bounds[1]
    active, paused, archived = [seed_world(case.now).space for _ in range(3)]
    Makerspace.objects.filter(pk=paused.pk).update(lifecycle_state="suspended")
    Makerspace.objects.filter(pk=archived.pk).update(archived_at=end, lifecycle_state="archived")
    scope = Makerspace.objects.filter(pk__in=[active.pk, paused.pk, archived.pk])
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        assert set(invoke(scope).values_list("pk", flat=True)) == {active.pk, paused.pk}


def bill_overdue(invoke, case, patch):
    from apps.managed_hosting import hosting_type
    from apps.managed_hosting.models import HostingInvoice, PlatformHostingBillingSettings
    from apps.space_controls.models import SpaceControlState

    world, day = seed_world(case.now), case.date
    patch.setattr(hosting_type, "is_hosted", lambda space: space.pk == world.space.pk)
    settings = PlatformHostingBillingSettings.load()
    settings.auto_enforce_enabled, settings.grace_days = True, 2
    settings.save(update_fields=["auto_enforce_enabled", "grace_days"])
    invoice = HostingInvoice.objects.create(makerspace=world.space, makerspace_id_snapshot=world.space.pk,
        makerspace_name=world.space.name, number=f"C-{world.space.pk}", status="open", description="Census",
        due_on=day - timedelta(days=2), amount_minor=100, currency="USD")
    states = SpaceControlState.objects.filter(makerspace=world.space, read_only_source="payment_overdue")
    for today in (day - timedelta(days=1), day):
        assert invoke(world.space.pk, today, allow_enforce=True) is None
        assert not states.exists()
    freeze(patch, case.bounds[1])
    assert invoke(world.space.pk, day + timedelta(days=1), allow_enforce=True).pk == world.space.pk
    assert states.get().read_only_at == case.bounds[1]
    HostingInvoice.objects.filter(pk=invoice.pk).update(status="paid", paid_at=case.bounds[1])
    assert invoke(world.space.pk, day + timedelta(days=1), allow_enforce=False) is None
    assert not states.exists()


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("devices.services_adapter_recording", "check_media_quota", adapter_bytes),
        ("devices.services_enrollment", "_check_reactivation_quota", reactivate_device),
        ("space_controls.write_policy", "retention_makerspaces", retention_spaces),
        ("managed_hosting.billing", "_reconcile_overdue", bill_overdue),
    )
}
DATABASE_CASES = {key("space_controls.write_policy", "retention_makerspaces"), key("managed_hosting.billing", "_reconcile_overdue")}
