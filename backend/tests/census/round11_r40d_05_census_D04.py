"""Lot D, shard 05: presence, shop reminder, counter-sale and incident limits, no database."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import UUID

from django.db.models import F, Q, Value

from tests.census.ad_common_census_D04 import DAY, freeze, register
from tests.census.r40de_rows_census_D04 import Rows
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def _around(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def waiver_consent(case, patch):
    """Only a registration for an event that has not ended carries the waiver."""
    from apps.events.models import Event, EventRegistration
    from apps.presence import guest_guard
    end = case.bounds[1]
    freeze(patch, end)
    patch.setattr(guest_guard.MakerspaceWaiver, "objects", Rows([NS(makerspace="m", is_active=True, version=2)]))
    waiver = guest_guard.MakerspaceWaiver.objects.first()
    patch.setattr(guest_guard, "module_enabled", lambda space, name: True)

    def registration(ends_at, where="m"):
        return NS(event=NS(makerspace=where, status=Event.Status.PUBLISHED, ends_at=ends_at), member="u",
                  status="registered", host_waiver=waiver, host_waiver_version_accepted=2)

    for ends_at, where, wanted in ((end - EDGE, "m", False), (end, "m", False), (end + EDGE, "m", True),
                                   (end + DAY, "other", False)):
        patch.setattr(EventRegistration, "objects", Rows([registration(ends_at, where)]))
        yield ("u", "m"), {}, wanted, None


def busy_machines(case, patch):
    """A booking holds a machine from its start instant until, not at, its end."""
    from apps.bookings.models import Booking
    from apps.machines.booking_gate import MACHINE_ACCESS_BOOKING_STATUSES
    from apps.machines.models import MachineSession
    from apps.makerspaces import platform
    from apps.presence import public_feed
    from apps.separability import registry
    patch.setattr(registry, "runtime_active", lambda name: True)
    patch.setattr(platform, "feature_enabled", lambda *a: True)
    patch.setattr(MachineSession, "objects", Rows([]))
    now = case.bounds[1]

    def booking(machine, starts, ends):
        return NS(space=NS(machine_id=machine, is_active=True), starts_at=starts, ends_at=ends,
                  status=next(iter(MACHINE_ACCESS_BOOKING_STATUSES)))

    patch.setattr(Booking, "objects", Rows([
        booking(1, now - EDGE, now + HOUR), booking(2, now, now + HOUR), booking(3, now + EDGE, now + HOUR),
        booking(4, now - HOUR, now - EDGE), booking(5, now - HOUR, now), booking(6, now - HOUR, now + EDGE),
        booking(7, now - HOUR, now + HOUR)]))
    machines = [NS(pk=i) for i in range(1, 7)]  # machine 7 belongs to another space
    yield ("space", machines, now), {}, {1, 2, 6}, None


def wall_now(case, patch):
    """The public panel judges every machine by one instant."""
    from apps.presence import public_feed
    seen = []
    patch.setattr(public_feed, "module_enabled", lambda space, name: True)
    patch.setattr(public_feed.Machine, "objects", Rows([]))
    patch.setattr(Rows, "order_by", lambda self, *names: self)
    patch.setattr(public_feed, "_held_ids", lambda space, rows: set())
    patch.setattr(public_feed, "_busy_ids", lambda space, rows, now: seen.append(now) or set())

    def pick(_result):
        got = list(seen)
        seen.clear()
        return got

    for at in _around(case):
        freeze(patch, at)
        yield ("space",), {}, [at], pick
        yield ("space",), {"now": case.bounds[0]}, [case.bounds[0]], pick


def shared_booking(case, patch):
    """A booking belongs to a visit if it was still on when the visit began."""
    from apps.bookings import booking_authority
    from apps.bookings.models import BookableSpace, Booking
    from apps.presence import related
    started = case.bounds[1]
    patch.setattr(related, "module_enabled", lambda space, name: True)
    patch.setattr(booking_authority, "can", lambda *a: True)
    patch.setattr(BookableSpace, "objects", Rows([]))
    patch.setattr(Rows, "order_by", lambda self, *names: self)
    session = NS(account_id=5, started_at=started)

    room = NS(name="Room")
    patch.setattr(booking_authority, "spaces_for", lambda actor, action, rows=None: [room])

    def booking(departed, ends):
        return NS(pk=1, space=room, member_id=5, status="confirmed", arrived_at=started - HOUR,
                  departed_at=departed, ends_at=ends, starts_at=started - HOUR)

    for departed, ends, wanted in ((started - EDGE, started + HOUR, False), (started, started + HOUR, True),
                                   (started + EDGE, started + HOUR, True), (None, started - EDGE, False),
                                   (None, started, True), (None, started + EDGE, True)):
        patch.setattr(Booking, "objects", Rows([booking(departed, ends)]))
        yield (NS(), "space", session, started + HOUR), {}, wanted, lambda got: got is not None

    window_end = started + HOUR  # and a visit does not see an arrival after its own end
    for arrived, wanted in ((window_end - EDGE, True), (window_end, True), (window_end + EDGE, False)):
        row = booking(None, window_end + HOUR)
        row.arrived_at = arrived
        patch.setattr(Booking, "objects", Rows([row]))
        yield (NS(), "space", session, window_end), {}, wanted, lambda got: got is not None


def reminder_steps(scenario, patch):
    """Each step is due from its day after payment, and only for three days."""
    from apps.shop import tasks
    from apps.shop.models import ShopOrder
    now = scenario.bounds[1]
    freeze(patch, now)
    day, timely = timedelta(days=1), tasks.TIMELY
    assert timely == timedelta(days=3)
    patch.setattr(tasks, "Coalesce", lambda subquery, fallback: fallback)
    patch.setattr(tasks, "Subquery", lambda rows: None)
    patch.setattr(tasks, "ExpressionWrapper", lambda expression, output_field: expression)
    patch.setattr(tasks, "Exists", lambda rows: Q(pk=-1))
    patch.setattr(tasks, "_sent_reminders", lambda: NS(filter=lambda **kwargs: None))
    patch.setattr(tasks, "_live", lambda rows: rows)
    patch.setattr(tasks, "_without_recent_failure", lambda rows, stage: rows)
    defaults = NS(first_reminder_days=3, second_reminder_days=7)
    patch.setattr(tasks, "ShopSettings", type("Saved", (), {
        "__init__": lambda self: self.__dict__.update(vars(defaults)), "objects": Rows([])}))
    first, second = 3 * day, 7 * day
    ages = (first - EDGE, first, first + timely - EDGE, first + timely, second - EDGE, second,
            second + timely - EDGE, second + timely)
    status = ShopOrder.PAID_STATUSES[0]
    patch.setattr(ShopOrder, "objects", Rows([
        NS(pk=pk, paid_at=now - age, reminders_sent=0, status=status) for pk, age in enumerate(ages, 1)]))
    patch.setattr(Rows, "order_by", lambda self, *names: self)
    # pk 2, 3: the first step; 6, 7: the second step. A first step that is timely but past the second is not sent.
    assert sorted(tasks.due_reminders(20)) == [2, 3, 6, 7], (scenario.name, tasks.due_reminders(20))


def counter_sale(case, patch):
    """The cashier's own sale stays correctable for thirty minutes."""
    from apps.shop import unit_scope
    end = case.bounds[1]
    freeze(patch, end)
    assert unit_scope.JUST_SOLD == timedelta(minutes=30)
    channel = NS(POS="pos")
    for created, wanted in ((end - unit_scope.JUST_SOLD - EDGE, False), (end - unit_scope.JUST_SOLD, True),
                            (end - unit_scope.JUST_SOLD + EDGE, True)):
        order = NS(channel="pos", Channel=channel, buyer_id=None, created_by_id=1, created_at=created)
        yield (NS(pk=1), order), {}, wanted, None


def _value(expression, row):
    """The two-column arithmetic of the planned instant, worked out on one stand-in row."""
    if isinstance(expression, F):
        return getattr(row, expression.name)
    if isinstance(expression, Value):
        return expression.value
    left, right = (_value(part, row) for part in expression.get_source_expressions())
    return {"+": lambda: left + right, "*": lambda: left * right}[expression.connector]()


def incident_closes(case, patch):
    """The incident stays open while a step is due: its planned instant is ``due_at`` plus its offset."""
    from apps.integrations import operation_failure_policy as policy
    from apps.operations import reminder_handover as module
    from apps.operations.models_reminders import ReminderSchedule
    now = case.bounds[1]
    closed = []
    patch.setattr(policy, "is_open", lambda *a: True)
    patch.setattr(policy, "safely", lambda **kwargs: closed.append(kwargs["space"]))

    class Planned(Rows):
        def alias(self, planned):
            return Planned([NS(planned=_value(planned.expression, row), **vars(row)) for row in self.rows])

        def filter(self, *args, **kwargs):
            return Planned(super().filter(*args, **kwargs).rows)

    def step(due, offset, space=123):
        return NS(source="s", state=ReminderSchedule.State.PENDING, due_at=due, offset_seconds=offset,
                  makerspace_id=space)

    for due, offset, still_due in ((now + HOUR - EDGE, -3600, True), (now + HOUR, -3600, True),
                                   (now + HOUR + EDGE, -3600, False)):
        rows = Planned([step(due, offset), step(now - DAY, 0, 999)])
        patch.setattr(module, "_reminders", lambda space, rows=rows: rows.filter(makerspace_id=space.pk))
        space = case.space()

        def pick(_result):
            got = len(closed)
            closed.clear()
            return got

        yield (space, NS(key="s"), now), {"closed": "done"}, 0 if still_due else 1, pick


def reopened_outbox(case, patch):
    """A reconciled outbox attempt is due again at the exact instant of the decision."""
    from django.conf import settings

    from apps.backup import cloud_continuity
    from apps.backup.managed import writers
    from apps.backup.managed.models import ManagedCaptureState
    from apps.operations import models
    from apps.operations.cloud_jobs import reconciliation as module
    from apps.operations.cloud_quotas import operator
    token = UUID(int=1)
    patch.setattr(operator, "require_operator", lambda actor: actor)
    patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_MODE", "managed", raising=False)
    patch.setattr(cloud_continuity, "current_operation", lambda: "op")
    patch.setattr(writers, "assert_capture_drained", lambda *a: None)
    patch.setattr(ManagedCaptureState, "objects", NS(get=lambda **k: NS(paused_by="p")))
    patch.setattr(module, "task_guard", lambda *a: nullcontext(NS(check=lambda: None)))
    patch.setattr(module, "transaction", NS(atomic=nullcontext))
    patch.setattr(module, "_require_domain_reconciled", lambda: None)
    patch.setattr(module, "record", lambda *a, **k: None)
    for at in _around(case):
        freeze(patch, at)
        state = NS(status="uncertain", token=token, generation=1, next_due_at=None, failure_code="x",
                   checkpoint={}, save=lambda **k: None)
        patch.setattr(models.CloudTaskState, "objects",
                      NS(select_for_update=lambda state=state: NS(get=lambda **k: state)))
        yield ("actor", str(token), "0" * 64), {}, ("deferred", at), \
            lambda _result, state=state: (state.status, state.next_due_at)


CASES = register((
    ("operations.reminder_handover", "close_if_settled", incident_closes),
    ("operations.cloud_jobs.reconciliation", "reconcile_outbox", reopened_outbox),
    ("presence.guest_guard", "registration_consent", waiver_consent),
    ("presence.public_feed", "_busy_ids", busy_machines),
    ("presence.public_feed", "machines_now", wall_now),
    ("presence.related", "_booking", shared_booking),
    ("shop.unit_scope", "own_fresh_sale", counter_sale),
))
CASES[key("shop.tasks", "due_reminders.days")] = reminder_steps
