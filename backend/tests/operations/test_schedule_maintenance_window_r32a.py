"""The Schedule's maintenance layer honours its half-open local-day window (decision 996): the day after the window is not listed."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.maintenance.models import MaintenanceSchedule
from apps.operations.schedule import build_schedule
from apps.machines.models import Machine, MachineType
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


def test_maintenance_due_the_day_after_the_window_is_not_listed():
    space = make_space("r32a-sched-window")
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"machines"})
    space.enabled_features = sorted(set(space.enabled_features or []) | {"machines.maintenance"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    actor = staff_account(space, "r32a-sched-manager", "space_manager")
    kind = MachineType.objects.create(makerspace=space, name="r32a type", slug="r32a-type")
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="r32a lathe")
    today = timezone.localdate()
    first = today + timedelta(days=1)
    rows = {offset: MaintenanceSchedule.objects.create(machine=machine, is_active=True, interval_days=30, next_due=first + timedelta(days=offset))
            for offset in (-1, 0, 1)}
    payload = build_schedule(actor, space, start=first.isoformat(), end=first.isoformat(), layers=["maintenance"])
    listed = {entry["id"] for entry in payload["entries"] if entry["layer"] == "maintenance"}
    assert listed == {rows[0].pk}, listed  # the old inclusive read of the exclusive bound also listed rows[1]
