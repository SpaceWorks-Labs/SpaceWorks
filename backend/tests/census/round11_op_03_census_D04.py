"""Round 11 lane ``op`` shard 03 (decision 760): persisted worlds, built by ``round11_op_world_census_D04``.

Shapes:

* **half-open window overlap** - ``starts_at < high AND ends_at > low``: a row that merely TOUCHES a window edge is
  outside, one microsecond inside it is in (bookings, events, presence sessions, event registrations).
* **liveness at an instant** - ``expires_at > now``: pay links, presence sessions.
* **local-day arithmetic over a stored setting** - a payment-terms / reminder / financial-year setting turned into a
  tenant-local midnight (``default_due_at``, ``_steps``, ``allocate_in_series``, ``due_window``, ``_space_today``).
* **absolute-duration retention** - ``sent_at < now - 90 days``: a fixed 90 x 24h, never a local day.
"""
from datetime import date, datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round10_expiry_census_D04 import edges
from tests.census.round11_op_world_census_D04 import (
    HOUR, ONE_DAY, billing_settings, booking, event, freeze_clock, fy_start_for, local_midnight, pay_link,
    pending_charge, presence_session, registration)
from tests.census.scenarios_census_D04 import EDGE, key


def seed_pair(case):
    return seed_world(case.now), seed_world(case.now)


def present_rows(case, invoke, patch):
    """``present_rows``: the wall display lists sessions strictly before their expiry, never ended, never another space."""
    world, stranger = seed_pair(case)
    start, end = case.bounds
    live = presence_session(world, start, end)
    presence_session(stranger, start, end)
    for at, expected in zip(edges(case), ([live.pk], [], []), strict=True):
        freeze_clock(patch, at)
        assert [row.pk for row in invoke(world.space)] == expected, at
    live.ended_at = start
    live.save(update_fields=["ended_at"])
    freeze_clock(patch, end - EDGE)
    assert list(invoke(world.space)) == []


def open_session(case, invoke, patch):
    """``open_session``: the member's newest unended session that has not expired at ``now``."""
    world, stranger = seed_pair(case)
    start, end = case.bounds
    live = presence_session(world, start, end)
    for at, expected in zip(edges(case), (live.pk, None, None), strict=True):
        freeze_clock(patch, at)
        row = invoke(world.actor, world.space)
        assert (row.pk if row else None) == expected, at
        assert invoke(stranger.actor, world.space) is None, at


def end_for_membership(case, invoke, patch):
    """``end_sessions_for_membership``: only a session still unexpired at ``now`` is ended, stamped with ``now``."""
    start, end = case.bounds
    for at, ended in zip(edges(case), (True, False, False), strict=True):
        world = seed_world(case.now)
        row = presence_session(world, start, end)
        freeze_clock(patch, at)
        invoke(world.actor, NS(user=world.actor, makerspace=world.space))
        row.refresh_from_db()
        if ended:
            assert (row.ended_at, row.end_reason, row.ended_by_id) == (at, "membership_revoked", world.actor.pk), at
        else:
            assert row.ended_at is None and row.end_reason == "", at


def default_due_at(case, invoke, patch):
    """``default_due_at``: raise-day plus the payment terms, as the tenant's local midnight (zero terms = now)."""
    world = seed_world(case.now)
    start, end = case.bounds
    billing_settings(world, payment_terms_days=7)
    for at, day in ((end - EDGE, case.date), (end, case.date + ONE_DAY), (start, case.date)):
        assert invoke(world.space, actor=world.actor, now=at) == local_midnight(day + 7 * ONE_DAY), at
    billing_settings(world, payment_terms_days=0)
    assert invoke(world.space, actor=world.actor, now=end) == end


def resolve_link(case, invoke, patch):
    """``resolve``: a pay link resolves strictly before its expiry; revoked, account-owned and oversized tokens never."""
    world = seed_world(case.now)
    start, end = case.bounds
    live = pay_link(world, pending_charge(world), "census-live", end)
    pay_link(world, pending_charge(world), "census-revoked", end, revoked_at=start)
    pay_link(world, pending_charge(world, member=world.actor), "census-owned", end)
    for at, expected in zip(edges(case), (live.pk, None, None), strict=True):
        freeze_clock(patch, at)
        row = invoke("census-live")
        assert (row.pk if row else None) == expected, at
        assert invoke("census-revoked") is None and invoke("census-owned") is None, at
    freeze_clock(patch, end - EDGE)
    assert invoke("") is None and invoke("x" * 129) is None


def numbering(case, invoke, patch):
    """``allocate_in_series``: the counter row is the FY of the LOCAL day; the series counts up inside one FY."""
    world = seed_world(case.now)
    start, end = case.bounds
    month = world.space.financial_year_start_month or 4
    last_local_march = datetime(2024, 4, 1, 3, 59, 59, 999999, tzinfo=dt_timezone.utc)  # 23:59:59.999999 on 31 Mar
    seen = {}
    for at in (end - EDGE, end, last_local_march, last_local_march + EDGE):
        freeze_clock(patch, at)
        fy = fy_start_for(at, month)
        seen[fy] = seen.get(fy, 0) + 1
        got = invoke(world.space, "census", "C-", taken=lambda number: False)
        assert (got.fy_start, got.sequence) == (fy, seen[fy]), at


def reminder_steps(case, invoke, patch):
    """``_steps``: the due local midnight and each reminder's offset in real seconds (a DST day is not 24 hours)."""
    world = seed_world(case.now)
    billing_settings(world, reminder_days_before=[3], reminder_days_after=[2], max_reminders=3)
    probes = [(at, day) for at, day in ((case.bounds[1] - EDGE, case.date), (case.bounds[1], case.date + ONE_DAY))]
    probes.append((datetime(2024, 3, 12, 12, tzinfo=dt_timezone.utc), date(2024, 3, 12)))  # 3 days back crosses 10 March
    for at, day in probes:
        due = local_midnight(day)
        offsets = tuple(int((local_midnight(day + step * ONE_DAY) - due).total_seconds()) for step in (-3, 0, 2))
        assert invoke(world.space, NS(due_at=at)) == (due, offsets), at
    assert invoke(world.space, NS(due_at=datetime(2024, 3, 12, 12, tzinfo=dt_timezone.utc)))[1][0] == -(3 * 86400 - 3600)


def due_window(case, invoke, patch):
    """``due_window``: ``today`` is the rest of the LOCAL day, ``soon`` the next three local days after it."""
    world = seed_world(case.now)
    start, end = case.bounds
    midnight = lambda days: local_midnight(case.date + days * ONE_DAY)  # noqa: E731
    for now, today, soon in (
            (end - EDGE, (end - EDGE, end), (end, midnight(4))),
            (start, (start, end), (end, midnight(4))),
            (end, (end, midnight(2)), (midnight(2), midnight(5)))):
        freeze_clock(patch, now)
        assert invoke(world.space.pk, "today") == today, now
        assert invoke(world.space.pk, "soon") == soon, now
    assert invoke(world.space.pk, "later") is None


def space_today(case, invoke, patch):
    """``_space_today``: the tenant's own local date, which differs from the UTC date at the day's edge."""
    world = seed_world(case.now)
    end = case.bounds[1]
    for at, day in ((end - EDGE, case.date), (end, case.date + ONE_DAY), (case.bounds[0], case.date)):
        freeze_clock(patch, at)
        assert invoke(world.space.pk) == day, at


def overlapping(case, invoke, patch):
    """``overlapping``: bookings overlapping [start, end) - touching a bound is outside, one microsecond inside is in."""
    world, stranger = seed_pair(case)
    start, end = case.bounds
    touching_start = booking(world, start - HOUR, start, "Ends at start")
    inside_start = booking(world, start - HOUR, start + EDGE, "Ends after start")
    touching_end = booking(world, end, end + HOUR, "Starts at end")
    inside_end = booking(world, end - EDGE, end + HOUR, "Starts before end")
    booking(stranger, start, end, "Foreign")
    assert {row.pk for row in invoke(world.space, (start, end))} == {inside_start.pk, inside_end.pk}
    assert {row.pk for row in invoke(world.space, (None, start))} == {touching_start.pk, inside_start.pk}
    assert {row.pk for row in invoke(world.space, (end, None))} == {touching_end.pk, inside_end.pk}


def events_window(case, invoke, patch):
    """``schedule._events``: published events overlapping [low, high), touching an edge excluded."""
    world = seed_world(case.now)
    start, end = case.bounds
    inside = event(world, start - HOUR, start + EDGE, "Ends after low")
    event(world, start - HOUR, start, "Ends at low")
    event(world, end, end + HOUR, "Starts at high")
    late = event(world, end - EDGE, end + HOUR, "Starts before high")
    assert [row["id"] for row in invoke(world.actor, world.space, start, end)] == [inside.pk, late.pk]


def stock_observations(case, invoke, patch):
    """``observations``: a rolling window keeps the snapshots whose LOCAL day lies in [local(low), local(high))."""
    from apps.inventory.models import InventoryStockSnapshot

    world = seed_world(case.now)
    start, end = case.bounds
    product = world.objects["product"]
    for offset in (-1, 0, 1):
        InventoryStockSnapshot.objects.create(makerspace=world.space, product=product, local_day=case.date + offset * ONE_DAY,
                                              available=1, issued=0, total=1, out_of_stock=False, below_reorder=False)
    days = lambda window: sorted(row.local_day for row in invoke(world.space, window))  # noqa: E731
    assert days((start, end)) == [case.date]
    assert days((start - EDGE, end)) == [case.date - ONE_DAY, case.date]
    assert days((None, end + ONE_DAY)) == [case.date - ONE_DAY, case.date, case.date + ONE_DAY]
    assert days(None) == [case.date - ONE_DAY, case.date, case.date + ONE_DAY]


def presence_overlap(case, invoke, patch):
    """``_presence_overlapping``: [started, ended) once ended, else [started, expires); touching an edge is outside."""
    world, running, expiring = seed_world(case.now), seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    touching = presence_session(world, start - 2 * HOUR, start, ended_at=start)
    after = presence_session(world, start - 2 * HOUR, start + EDGE, ended_at=start + EDGE)
    entering = presence_session(world, end - EDGE, end + HOUR, ended_at=end + HOUR)
    assert {row.pk for row in invoke(world.space, start, end)} == {after.pk, entering.pk}
    assert touching.pk not in {row.pk for row in invoke(world.space, start, end)}
    presence_session(running, end, end + HOUR)  # opens exactly at the window's end: outside
    assert list(invoke(running.space, start, end)) == []
    presence_session(expiring, start - HOUR, start)  # open but expires exactly at the window's start: outside
    assert list(invoke(expiring.space, start, end)) == []
    third = seed_world(case.now)
    kept = presence_session(third, start - HOUR, start + EDGE)
    assert [row.pk for row in invoke(third.space, start, end)] == [kept.pk]


def ended_registrations(case, invoke, patch):
    """``ended_event_registrations``: a registration's event has ended AT its end instant, not before."""
    world = seed_world(case.now)
    end = case.bounds[1]
    row = registration(event(world, end - 2 * HOUR, end), world.actor)
    assert list(invoke(end - EDGE)) == []
    assert [item["pk"] for item in invoke(end)] == [row.pk]
    assert [item["pk"] for item in invoke(end + EDGE)] == [row.pk]


def event_end_times(case, invoke, patch):
    """``event_end_times``: maps a linked session to its event's end once ``now`` reaches it."""
    world = seed_world(case.now)
    end = case.bounds[1]
    row = registration(event(world, end - 2 * HOUR, end), world.actor)
    linked, unlinked = NS(pk=71, event_registration_id=row.pk), NS(pk=72, event_registration_id=None)
    assert invoke([linked, unlinked], end - EDGE) == {}
    assert invoke([linked, unlinked], end) == {71: end}
    assert invoke([unlinked], end + EDGE) == {}


def terminal_rows(case, invoke, patch):
    """``_terminal_rows``: sent logs older than exactly 90 x 24h are retention-eligible; the cutoff row stays."""
    from apps.integrations.models import NotificationDeliveryLog

    world = seed_world(case.now)
    end = case.bounds[1]
    cutoff = end - timedelta(days=90)

    def log(sent_at, status="sent"):
        return NotificationDeliveryLog.objects.create(makerspace=world.space, channel="telegram", feature="events",
                                                      event="registered", text_body="census", status=status,
                                                      sent_at=sent_at)

    stale, edge_row = log(cutoff - EDGE), log(cutoff)
    log(cutoff + EDGE)
    log(cutoff - ONE_DAY, status="queued")  # not terminal, however old
    got = invoke(NotificationDeliveryLog.objects.filter(makerspace=world.space), end)
    assert [row.pk for row in got] == [stale.pk] and edge_row.pk not in {row.pk for row in got}


_WITNESSES = (
    ("presence.display", "present_rows", present_rows),
    ("presence.guest_guard", "open_session", open_session),
    ("presence.services_claim", "end_sessions_for_membership", end_for_membership),
    ("payments.due_dates", "default_due_at", default_due_at),
    ("payments.pay_links", "resolve", resolve_link),
    ("payments.numbering_fy", "allocate_in_series", numbering),
    ("payments.reminders", "_steps", reminder_steps),
    ("operations.ledger_due_window", "due_window", due_window),
    ("operations.reports_maintenance", "_space_today", space_today),
    ("operations.reports_booking_trends", "overlapping", overlapping),
    ("operations.schedule", "_events", events_window),
    ("operations.reports_ab_stock", "observations", stock_observations),
    ("operations.related_facts_sections", "_presence_overlapping", presence_overlap),
    ("presence.event_attendance", "ended_event_registrations", ended_registrations),
    ("presence.event_attendance", "event_end_times", event_end_times),
    ("notifications.retention", "_terminal_rows", terminal_rows),
)
CASES = {key(module, name): callable_case(key(module, name), lambda invoke, scenario, patch, w=witness:
                                          w(scenario, invoke, patch))
         for module, name, witness in _WITNESSES}
DATABASE_CASES = set(CASES)


# The function no longer reads a clock, so its key is not a registry case; the proof still runs
# (test_moved_time_rules_de_census_D04).
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/operations/schedule.py::_events",  # the clock is read by operations.schedule._machine_jobs
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
