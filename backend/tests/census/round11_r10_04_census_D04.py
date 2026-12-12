"""Round 11 round-10 shard 04 (decision 832): ONE maintenance / membership-renewal world, many rows.

* ``maintenance.reminders.discover`` / ``build``  a calendar maintenance reminder is queued at the LOCAL midnight of
  ``next_due + grace + 1`` (overdue: ``next_due < local today - grace``) or ``next_due - lead`` (due soon: ``today <= next_due
  <= today + lead``); ``build`` drops a due-soon notice once ``next_due`` is before the local today
* ``maintenance.services_shared.clean_performed_at``  a missing instant is ``now``; a naive one is refused
* ``reports_membership_l4_terms.build_membership_renewals`` (+ ``.renewed``)  a term is renewed when a successor starts in
  ``[ends_at - 1 day, ends_at + grace days]`` (absolute ``timedelta`` bounds); renewal periods are the space's local months
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from types import SimpleNamespace as NS

from rest_framework.exceptions import ValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_mm_world_census_D04 import clock, machines_world
from tests.census.round11_r5_world_census_D04 import tenants
from tests.census.round11_r8_world_census_D04 import term_of_new_member
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
NY = ZoneInfo("America/New_York")


def _midnight(day):
    return datetime.combine(day, time.min, tzinfo=NY)


def _schedule(world, due):
    from apps.maintenance.models import MaintenanceSchedule
    return MaintenanceSchedule.objects.create(machine=world.machine, description="census", interval_days=30,
                                              next_due=due, trigger="days")


def _subject(schedule):
    return f"{schedule.pk}:{schedule.next_due}"  # ``unfinished`` annotates this as ``reminder_subject``


def discover(invoke, case, patch):
    from apps.maintenance import reminders
    world = machines_world(case, "disc")
    end = case.bounds[1]
    policy = reminders.policy_values(world.space, world.machine.machine_type_id)
    lead, grace = policy["reminder_lead_days"], policy["grace_days"]
    assert lead > 0, "the default policy must give a due-soon lead for this proof"
    overdue = _schedule(world, case.date - timedelta(days=grace))  # reminder at midnight(next_due + grace + 1) = end
    soon = _schedule(world, case.date + timedelta(days=1 + lead))  # reminder at midnight(next_due - lead) = end
    # the "overdue" schedule is due on the scenario day itself: until the local day rolls over it is also a valid due-soon one
    before = {(_subject(overdue), "due_soon"): _midnight(case.date - timedelta(days=lead))}
    after = {(_subject(overdue), "overdue"): end, (_subject(soon), "due_soon"): end}
    for at, found in ((end - EDGE, before), (end, after), (end + EDGE, after)):
        got = {(row.subject, row.kind): row.due_at for row in invoke(world.space, at, 100, None)
               if row.subject in {_subject(overdue), _subject(soon)}}
        assert got == found, (case.name, at, got, lead, grace)


def build(invoke, case, patch):
    from apps.maintenance import reminders
    world = machines_world(case, "build")
    end = case.bounds[1]
    policy = reminders.policy_values(world.space, world.machine.machine_type_id)
    lead, grace = policy["reminder_lead_days"], policy["grace_days"]
    soon = _schedule(world, case.date)
    due_at = reminders.reminder_time(world.space, soon, "due_soon")
    reminder = NS(kind="due_soon", offset_seconds=0, subject=f"{soon.pk}:{soon.next_due}", due_at=due_at)
    assert invoke(world.space, reminder, end - EDGE, None) is not None, case.name  # still the local day of next_due
    assert invoke(world.space, reminder, end, None) is None, case.name  # the next local day: the notice is stale
    late = NS(kind="overdue", offset_seconds=0, subject=reminder.subject,
              due_at=reminders.reminder_time(world.space, soon, "overdue"))
    assert invoke(world.space, late, end + 30 * DAY, None) is not None, (case.name, lead, grace)


def performed_at(invoke, case, patch):
    clock(patch, case.now)
    assert invoke(None) == case.now
    assert invoke(case.bounds[1]) == case.bounds[1]
    naive = datetime(case.date.year, case.date.month, case.date.day, 12)
    try:
        invoke(naive)
    except ValidationError:
        return
    raise AssertionError(("a naive instant was accepted", case.name))


def renewed(invoke, case, patch):
    from apps.makerspaces.models import MembershipTerm
    end = case.bounds[1]
    grace = 3
    probes = ((end - DAY - EDGE, 0), (end - DAY, 1), (end + timedelta(days=grace), 1), (end + timedelta(days=grace) + EDGE, 0))
    for at, expect in probes:
        own = tenants(mk_world(case))[0]  # the world's own member also holds a term ending at ``end`` (never renewed)
        term = term_of_new_member(own, end, ends=True)
        term.plan.renewal_grace_days = grace
        term.plan.save(update_fields=["renewal_grace_days"])
        MembershipTerm.objects.create(membership=term.membership_row, plan=term.plan, starts_at=at,
                                      ends_at=end + 200 * DAY)
        rows = invoke(own.space.pk, now=end + 40 * DAY, actor=own.actor).records
        assert sum(row["due"] for row in rows) == 2, (case.name, at)
        assert sum(row["renewed"] for row in rows) == expect, (case.name, at)


_REMINDERS = "maintenance.reminders"
_RENEWALS = "operations.reports_membership_l4_terms"
CASES = {
    key(_REMINDERS, "discover"): callable_case(key(_REMINDERS, "discover"), discover),
    key(_REMINDERS, "build"): callable_case(key(_REMINDERS, "build"), build),
    key("maintenance.services_shared", "clean_performed_at"): callable_case(
        key("maintenance.services_shared", "clean_performed_at"), performed_at),
    key(_RENEWALS, "build_membership_renewals.renewed"): callable_case(
        key(_RENEWALS, "build_membership_renewals"), renewed),
    key(_RENEWALS, "build_membership_renewals"): callable_case(key(_RENEWALS, "build_membership_renewals"), renewed),
}
DATABASE_CASES = {name for name in CASES if "clean_performed_at" not in name}
