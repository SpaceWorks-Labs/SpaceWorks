"""Round 27 shard 06 (decisions 627, 760, 996): half-open windows over persisted rows, two small readers.

Each is built from rows at the edges of the New York scenario day and compared with the stated rule (a stranger tenant's row must never appear):

* ``schedule._shifts``                    shifts overlap ``[low, high)``: ``starts_at < high`` and ``ends_at > low`` (touching an edge is outside)
* ``sources_events._registrations``       a pending / waitlisted registration is listed while its event has not ended: ``event.ends_at >= now`` (INCLUSIVE at ``now``)

``reports_health._maintenance_rows`` left the D04 inventory with persona-fx-machines r2 F5: its overdue count now
reads ``maintenance.meters.calendar_due_q`` (due today counts, usage-only schedules never do), so it carries no time
signal of its own. ``tests/operations/test_persona_fx_machines_report_overdue.py`` proves that rule, and keeps the
former ``health_rows`` case (log window, stranger space, overdue edges) as a plain test outside ``CASES``.
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_op_world_census_D04 import HOUR, event, registration
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def ctx_of(world):
    from apps.accounts.models import User
    from apps.makerspaces.models import Makerspace
    return {Makerspace: world.space, User: world.actor}


def shift_of(world, ev, starts_at, ends_at):
    from apps.events.contributions.models_shifts import EventShift
    from apps.events.contributions.models_roles import EventRolePosting
    posting = fill(EventRolePosting, ctx_of(world), event=ev, makerspace=world.space, role="volunteer", title="Census posting",
                   opens_at=starts_at - DAY, closes_at=starts_at, state="open")
    return fill(EventShift, ctx_of(world), event=ev, posting=posting, makerspace=world.space, starts_at=starts_at, ends_at=ends_at,
                signup_deadline=starts_at, task="Census shift " + uuid4().hex[:6])


def shifts_window(invoke, case, patch):
    start, end = case.bounds
    worlds = seed_world(case.now), seed_world(case.now)
    own, stranger = worlds
    rows = (("touch_low", start - HOUR, start, False), ("inside_low", start - HOUR, start + EDGE, True), ("touch_high", end, end + HOUR, False),
            ("inside_high", end - EDGE, end + HOUR, True), ("before", start - 2 * HOUR, start - HOUR, False))
    for name, low, high, inside in rows:
        made = [shift_of(world, event(world, low - DAY, high + DAY, name), low, high) for world in worlds]
        found = {entry["id"] for entry in invoke(own.actor, own.space, start, end)}
        assert (made[0].pk in found) is inside, (case.name, name)
        assert made[1].pk not in found, (case.name, name, "foreign tenant")


def pending_registration(world, ends_at, status="pending_approval"):
    row = registration(event(world, ends_at - HOUR, ends_at, "Census " + uuid4().hex[:6]), world.actor)
    type(row).objects.filter(pk=row.pk).update(status=status)
    return row


def listed_registrations(invoke, case, patch):
    end = case.bounds[1]
    own, stranger = seed_world(case.now), seed_world(case.now)
    for at, listed in ((end - EDGE, True), (end, True), (end + EDGE, False)):
        for status in ("pending_approval", "waitlisted"):
            row, foreign = pending_registration(own, end, status), pending_registration(stranger, end, status)
            found = {item.pk for item in invoke(own.actor, own.space, at)}
            assert (row.pk in found) is listed, (case.name, status, at)
            assert foreign.pk not in found, (case.name, status, at, "foreign tenant")


_S, _R = "operations.schedule", "operations.requests_hub.sources_events"
CASES = {
    key(_S, "_shifts"): callable_case(key(_S, "_shifts"), shifts_window),
    key(_R, "_registrations"): callable_case(key(_R, "_registrations"), listed_registrations),
}
DATABASE_CASES = set(CASES)
