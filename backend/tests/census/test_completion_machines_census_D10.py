"""Every measured machine status pair, with the maintenance ledger on and off."""
from itertools import product

import pytest
from django.db import transaction

from apps.audit.models import AuditLog
from apps.core.lock_order import lock_makerspaces
from apps.machines.models import Machine, MachineDowntime
from apps.machines.models_tracking import MachineStatusEvent
from apps.machines.status_tracking import change_status
from tests.census.adapters.d10_factory import seeded_world
from tests.census.discovery_census_D10 import choices

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]
DOWN = {"maintenance", "offline"}


def test_machine_saved_statuses_have_measured_pair_contracts():
    assert set(choices(Machine)) == {"idle", "running", "reserved", "maintenance", "offline"}


@pytest.mark.parametrize("source,target", list(product(choices(Machine), repeat=2)))
@pytest.mark.parametrize("enabled", [False, True], ids=["maintenance-off", "maintenance-on"])
def test_measured_status_command_from_every_live_pair(source, target, enabled):
    w = seeded_world(False)
    machine = w.objects["machine"]
    if not enabled:
        w.space.enabled_features = [key for key in w.space.enabled_features if key != "machines.maintenance"]
        w.space.save(update_fields=["enabled_features"])
    Machine.objects.filter(pk=machine.pk).update(status=source)
    opened = (MachineDowntime.objects.create(makerspace=w.space, machine=machine, kind=source,
              started_by=w.actor, reason="Existing downtime") if enabled and source in DOWN else None)
    audits = AuditLog.objects.count()
    facts = MachineStatusEvent.objects.count()
    with transaction.atomic():
        lock_makerspaces((w.space.pk,), role="write")  # the order every caller takes
        locked = Machine.objects.select_for_update().get(pk=machine.pk)
        assert change_status(locked, target, source="census", actor=w.actor, reason="D10 measured move") == []  # no booking to cancel here
    machine.refresh_from_db()
    assert machine.status == target
    changed = source != target
    assert MachineStatusEvent.objects.count() == facts + int(changed)
    if changed:
        assert list(MachineStatusEvent.objects.filter(machine=machine).values_list(
            "makerspace_id", "from_status", "to_status", "source")) == [(w.space.pk, source, target, "census")]
    expected = ["machine.status_changed"] if changed else []
    if changed and opened is not None:
        expected.append("machine_downtime.ended")
    if changed and enabled and target in DOWN:
        expected.append("machine_downtime.started")
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == expected
    if changed:
        audit = AuditLog.objects.order_by("pk")[audits]
        assert (audit.actor_id, audit.makerspace_id, audit.target_id, audit.meta) == (
            w.actor.pk, w.space.pk, str(machine.pk), {"old": source, "new": target, "source": "census"})
    periods = MachineDowntime.objects.filter(machine=machine)
    assert periods.count() == int(opened is not None) + int(changed and enabled and target in DOWN)
    if opened is not None:
        opened.refresh_from_db()
        assert (opened.ended_at is not None) is changed
        assert opened.ended_by_id == (w.actor.pk if changed else None)
    assert periods.filter(ended_at__isnull=True).count() == int(enabled and target in DOWN)
    # This helper intentionally saves updated_at even for the same status. Replay
    # must nevertheless append no measured event, downtime period or audit.
    after = (MachineStatusEvent.objects.count(), list(periods.order_by("pk").values()), AuditLog.objects.count())
    with transaction.atomic():
        lock_makerspaces((w.space.pk,), role="write")  # the order every caller takes
        locked = Machine.objects.select_for_update().get(pk=machine.pk)
        assert change_status(locked, target, source="census", actor=w.actor) == []
    assert (MachineStatusEvent.objects.count(), list(periods.order_by("pk").values()), AuditLog.objects.count()) == after
