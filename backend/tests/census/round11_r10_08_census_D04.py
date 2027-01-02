"""Round 11 round-10 shard 08 (decision 832): membership renewals and the notices that follow them - ONE renewal world.

A renewing plan (``auto_renew``, ``renewal_open_days = 3``, price 0) and a term that ends at the LOCAL midnight four days after the
scenario day. The sweep opens the next term when ``local(ends_at).date() - local(now).date() <= renewal_open_days`` - local DATES,
so the answer flips exactly when the space's own day rolls over (the next local midnight, never the UTC midnight):

* ``_process`` / ``run_membership_renewals``  the successor term opens at ``end`` and not at ``end - 1us``; a term past its grace expires
* ``_open_next``  a successor starts at the predecessor's end (backdated), or at ``now`` for a ``payment_day`` plan renewed late
* ``_retry_state``  the next checkout attempt is ``now + 24 h`` of ELAPSED time while attempts remain, none after
* ``notifications_p2_terms.eligible``  a ``grace_started`` notice is live in ``[ends_at, grace_end)`` and a ``lapsed`` one from ``grace_end``,
  where ``grace_end`` adds the plan's grace days to the term's LOCAL end (wall days)
* ``machines.notifications_p2_maintenance.eligible``  a due-soon / overdue notice is deliverable only once its local-midnight instant has
  passed, and a due-soon one dies when ``next_due`` is before the local today
"""
from collections import defaultdict
from datetime import datetime, time, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_mm_world_census_D04 import machines_world
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.round11_r8_world_census_D04 import term_of_new_member
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)
OPEN_DAYS = 3


def _midnight(day):
    return datetime.combine(day, time.min, tzinfo=NY)


def _renewing(tenant, ends, **plan):
    term = term_of_new_member(tenant, ends, ends=True)
    term.plan.auto_renew, term.plan.renewal_open_days = True, OPEN_DAYS
    for name, value in plan.items():
        setattr(term.plan, name, value)
    term.plan.save()
    return term


def _counts():
    return defaultdict(int)


def _successors(term):
    from apps.makerspaces.models import MembershipTerm
    return list(MembershipTerm.objects.filter(renewed_from=term))


def process(invoke, case, patch):
    from apps.makerspaces.models import MembershipTerm
    end = case.bounds[1]
    for at, opens in ((end - EDGE, False), (end, True)):
        own = tenants(mk_world(case))[0]
        term = _renewing(own, _midnight(case.date + 4 * DAY))
        freeze(patch, at)
        counts = _counts()
        invoke(term.pk, at, counts)
        assert (counts["opened"], len(_successors(term))) == ((1, 1) if opens else (0, 0)), (case.name, at)
    own = tenants(mk_world(case))[0]  # a term ending at the instant expires when the clock reaches it (no grace days)
    for at, expired in ((end - EDGE, False), (end, True)):
        term = _renewing(own, end)
        freeze(patch, at)
        counts = _counts()
        invoke(term.pk, at, counts)
        assert (counts["expired"], MembershipTerm.objects.get(pk=term.pk).status) == (
            (1, "expired") if expired else (0, "active")), (case.name, at)
        own = tenants(mk_world(case))[0]


def run_all(invoke, case, patch):
    end = case.bounds[1]
    for at, opens in ((end - EDGE, 0), (end, 1)):
        own = tenants(mk_world(case))[0]
        term = _renewing(own, _midnight(case.date + 4 * DAY))
        freeze(patch, at)
        got = invoke(now=at, makerspace_id=own.space.pk)
        assert (got["opened"], len(_successors(term))) == (opens, opens), (case.name, at, dict(got))


def open_next(invoke, case, patch):
    end = case.bounds[1]
    for late, plan, starts in ((end - EDGE, {}, end), (end, {}, end), (end + DAY, {}, end),
                               (end + DAY, {"late_renewal": "payment_day"}, end + DAY)):
        own = tenants(mk_world(case))[0]
        term = _renewing(own, end, **plan)
        freeze(patch, late)
        assert invoke(term, late) is True, (case.name, late, plan)
        (follow,) = _successors(term)
        assert follow.starts_at == starts, (case.name, late, plan)
        assert invoke(term, late) is False  # opened once: the successor is never duplicated


def retry_state(invoke, case, patch):
    for attempts, retry in ((0, True), (1, True), (2, False)):
        own = tenants(mk_world(case))[0]
        term = _renewing(own, case.bounds[1], renewal_retries=2)
        term.renewal_attempts = attempts
        invoke(term, case.now)
        term.refresh_from_db()
        assert term.renewal_attempts == attempts + 1, case.name
        assert term.renewal_retry_at == (case.now + timedelta(hours=24) if retry else None), (case.name, attempts)


def term_eligible(invoke, case, patch):
    from apps.makerspaces.notifications_p2_terms import term_revision
    own = tenants(mk_world(case))[0]
    end = case.bounds[1]
    term = _renewing(own, end, renewal_grace_days=2)
    grace = _midnight(case.date + 3 * DAY)  # ends_at is the local midnight; two WALL days later
    def envelope(event):
        return NS(makerspace_id=own.space.pk, source_id=term.pk, recipient_id=term.membership_row.user_id, event=event,
                  revision=term_revision(term, event), context={})
    for event, probes in (("grace_started", ((end - EDGE, False), (end, True), (grace - EDGE, True), (grace, False))),
                          ("lapsed", ((end, False), (grace - EDGE, False), (grace, True)))):
        for at, live in probes:
            freeze(patch, at)
            assert invoke(envelope(event)) is live, (case.name, event, at)


def maintenance_eligible(invoke, case, patch):
    from apps.machines.notifications_p2_maintenance import version
    from apps.maintenance import reminders
    from apps.maintenance.models import MaintenanceSchedule
    world, end = machines_world(case, "elig"), case.bounds[1]
    policy = reminders.policy_values(world.space, world.machine.machine_type_id)
    lead, grace = policy["reminder_lead_days"], policy["grace_days"]

    def row(due):
        return MaintenanceSchedule.objects.create(machine=world.machine, description="census", interval_days=30,
                                                  next_due=due, trigger="days")

    def envelope(schedule, event):
        return NS(makerspace=world.space, makerspace_id=world.space.pk, source_id=schedule.pk, audience="staff", event=event,
                  recipient_id=None, revision=version(schedule), context={"schedule": True}, scope={})

    overdue, soon, stale = row(case.date - timedelta(days=grace)), row(case.date + timedelta(days=1 + lead)), row(case.date)
    for at, expect in ((end - EDGE, (False, False, True)), (end, (True, True, False))):
        freeze(patch, at)
        got = (invoke(envelope(overdue, "overdue")), invoke(envelope(soon, "due_soon")), invoke(envelope(stale, "due_soon")))
        assert got == expect, (case.name, at, got, lead, grace)


_RENEW = "makerspaces.membership_renewals"
_CASES = ((_RENEW, "_process", process), (_RENEW, "run_membership_renewals", run_all), (_RENEW, "_open_next", open_next),
          (_RENEW, "_retry_state", retry_state), ("makerspaces.notifications_p2_terms", "eligible", term_eligible),
          ("machines.notifications_p2_maintenance", "eligible", maintenance_eligible))
CASES = {key(module, name): callable_case(key(module, name), exercise) for module, name, exercise in _CASES}
DATABASE_CASES = set(CASES)
