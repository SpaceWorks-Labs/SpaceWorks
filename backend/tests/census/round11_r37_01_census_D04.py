"""Round 37 shard 01 (decisions 627, 760, 1046): the three stored-instant comparisons the D04 close review (items 1.2 and 5) found hiding behind exemptions or non-time listings.

None of them reads a clock; each compares two STORED instants, so every proof builds the stored instants one microsecond either side of the compared pair
(the scenario day's end, a different instant from the UTC midnight in all five New York scenarios) and asserts both sides.

* ``bookings.services_bookings._validate``      ``ends_at <= starts_at`` is refused (equal and earlier), ``ends_at = starts_at + 1us`` passes; a naive datetime is refused first
* ``machines.lockout_batch.schedules_annotation``  the meter window of the SQL twin of ``reminders_meters.discover``: usage with ``created_at >= meter_started_at`` and service runs with
  ``completed_at >= meter_started_at`` / ``failed_at >= meter_started_at`` count (inclusive edge), one microsecond earlier does not
* ``integrations.destination_health.dead``       (proved through its Beat row in ``round11_r32d_16``, ``dead_window`` below) a delivery counts toward the five-failure window only when
  ``created_at > destination.updated_at`` (STRICT: a delivery stamped at the edit instant is ignored, ``+1us`` counts)
"""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def booking_validate(invoke, case, patch):
    from rest_framework import serializers
    from apps.bookings.models import Booking
    from tests.census.round11_ad2_world_census_D04 import bookable
    room = bookable(mk_world(case))
    start = case.bounds[1]

    def candidate(starts_at, ends_at):
        return Booking(space=room, name="Census", email="census@example.test", starts_at=starts_at, ends_at=ends_at, status="confirmed")

    for ends_at, refused in ((start - EDGE, True), (start, True), (start + EDGE, False)):
        row = candidate(start, ends_at)
        if refused:
            try:
                invoke(row)
            except serializers.ValidationError as caught:
                assert set(caught.detail) == {"ends_at"}, (case.name, ends_at, caught.detail)
            else:
                raise AssertionError((case.name, "ends_at <= starts_at must be refused", ends_at))
        else:
            assert invoke(row) is None, (case.name, ends_at)
    naive = start.replace(tzinfo=None)
    for field, row in (("starts_at", candidate(naive, start + DAY)), ("ends_at", candidate(start, naive + DAY))):
        try:
            invoke(row)
        except serializers.ValidationError as caught:
            assert field in caught.detail, (case.name, field, caught.detail)
        else:
            raise AssertionError((case.name, "naive", field))


def meter_window(invoke, case, patch):
    from django.utils import timezone
    from apps.machines.models import Machine, MachineServiceRequest, MachineUsageEntry, ServiceBucket
    from apps.maintenance import services
    from apps.maintenance.models import MaintenanceSchedule
    from tests.maintenance.helpers import make_machine_setup
    edge = case.bounds[1]  # meter_started_at
    space, actor, machine, _ = make_machine_setup("r37-m-" + uuid4().hex[:8])
    space.enabled_features = sorted(set(space.enabled_features) | {"maintenance.meters", "maintenance.reminders"})
    space.save(update_fields=["enabled_features"])
    schedule = services.create_schedule(machine, actor=actor, description="Lubricate", interval_days=30,
                                        next_due=timezone.localdate() + 30 * DAY, trigger="usage", usage_hours=Decimal("2"))
    MaintenanceSchedule.objects.filter(pk=schedule.pk).update(meter_started_at=edge, blocks_use=True)  # the annotation reads active blocks_use schedules only
    bucket = ServiceBucket.objects.create(machine=machine, name="Jobs")

    def reading():
        [row] = Machine.objects.filter(pk=machine.pk).annotate(rows=invoke()).values_list("rows", flat=True).get()
        return Decimal(str(row["hours"])), int(row["jobs"])

    def usage(at):
        freeze(patch, at)  # MachineUsageEntry is append-only: it is built AT the instant, never aged
        MachineUsageEntry.objects.create(machine=machine, hours=Decimal("1"), source="typed_manual")

    def run(status, **stamped):
        MachineServiceRequest.objects.create(bucket=bucket, makerspace=space, requester=actor, assigned_machine=machine,
                                             title="Done", status=status, actual_minutes=60, **stamped)

    assert reading() == (Decimal("0"), 0), case.name
    usage(edge - EDGE)
    run("completed", completed_at=edge - EDGE)
    run("failed", failed_at=edge - EDGE)
    assert reading() == (Decimal("0"), 0), (case.name, "one microsecond before meter_started_at counts nothing")
    usage(edge)
    assert reading() == (Decimal("1"), 1), (case.name, "usage at meter_started_at counts")
    run("completed", completed_at=edge)
    assert reading() == (Decimal("2"), 2), (case.name, "a completed run at meter_started_at counts")
    run("failed", failed_at=edge)
    assert reading() == (Decimal("3"), 3), (case.name, "a failed run at meter_started_at counts")
    usage(edge + EDGE)
    assert reading() == (Decimal("4"), 4), (case.name, "after the edge counts")


def _destination(world, updated_at, patch):
    from apps.integrations.models_destinations import NotificationDestination
    freeze(patch, updated_at)  # auto_now: the edit instant is the clock that created the row
    return NotificationDestination.objects.create(makerspace=world.space, channel="telegram", label="Desk " + uuid4().hex[:6], telegram_chat_id="-1")


def dead_window(case, patch):
    """Five failed deliveries switch a room off only when they are all STRICTLY newer than the room's last edit."""
    from apps.integrations import destination_health
    from apps.integrations.models_notifications import NotificationDeliveryLog
    world = mk_world(case)
    edited = case.bounds[1]

    def probe(*stamps):
        destination = _destination(world, edited, patch)
        for at in stamps:
            freeze(patch, at)  # the log is append-only: built at the instant
            fill(NotificationDeliveryLog, world.ctx, makerspace=world.space, destination=destination,
                 channel="telegram", status="failed", attempts=1)
        return destination_health.dead(destination)

    assert probe(*[edited] * 5) is False, (case.name, "a delivery stamped at the edit instant is ignored")
    assert probe(*[edited + EDGE] * 5) is True, (case.name, "+1us counts")
    assert probe(edited, *[edited + EDGE] * 4) is False, (case.name, "four counted + one at the edit instant is not five")
    assert probe(*[edited - EDGE] * 5) is False, (case.name, "before the edit")
    assert probe(edited - EDGE, *[edited + EDGE] * 4) is False, (case.name, "four counted + one before the edit")
    assert probe(*[edited + EDGE] * 4) is False, (case.name, "four failures are below the window")


_K = (("bookings.services_bookings", "_validate", booking_validate), ("machines.lockout_batch", "schedules_annotation", meter_window))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
DATABASE_CASES = set(CASES)
