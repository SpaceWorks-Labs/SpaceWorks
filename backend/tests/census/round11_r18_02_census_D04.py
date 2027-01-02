"""Round 18 shard 02 (decisions 627, 760): local-time helpers, accounting export windows, the membership pause and the public month counter.

Decision 627 defect FIXED here: ``public_page_live_counts.month_bounds`` took the DEPLOYMENT zone's month for a tenant's "events this month" counter; it now takes the space-local
month (a ``space`` argument, ``month_event_count`` passes it).  The oracle is an independent ``ZoneInfo`` midnight, not the product helper.

* ``local_time.local_wall_to_utc``  first fold for an ambiguous wall time, a gap shifts forward (spring 02:30 -> 03:00 EDT)
* ``accounting_export.date_window`` / ``build_journal``  the inclusive LOCAL dates ``first..last`` map to ``[midnight(first), midnight(last + 1))`` (23/25 h on a DST day)
* ``JournalQuerySerializer.validate``  a range of more than ``MAX_DAYS`` calendar days (date subtraction, no zone) is refused
* ``membership_freeze_services._resume_instant``  "today" is the space's LOCAL date and the resume instant is that day's local midnight; ``due_freezes``  due when ``resume_at <= now``
* ``public_page_live_counts.month_bounds`` / ``public_page_derived.month_event_count``  the space-local month, ``[start, end)``
* ``notices.live_q`` / ``public_notices`` / ``member_notices`` / ``readable_live`` / ``get_status`` / ``_local``  started when ``starts_at <= now``, live while ``ends_at > now`` (STRICT)
"""
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS
from unittest import mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module
from tests.census.round11_r18_world_census_D04 import DAY, EDGE, NY, day_of, member_world, oracle_midnight, probes
from tests.census.round11_r5_world_census_D04 import freeze, liveness, make
from tests.census.scenarios_census_D04 import key

_M = "makerspaces."


def wall_to_utc(invoke, case, patch):
    space, day = case.space(), day_of(case)
    literal = {"spring": ("2024-03-10T06:30:00+00:00", "2024-03-10T07:30:00+00:00"),  # 01:30 EST; 02:30 does not exist -> shifted forward by the 1 h gap to 03:30 EDT
               "fall": ("2024-11-03T05:30:00+00:00", "2024-11-03T07:30:00+00:00")}  # 01:30 ambiguous -> first fold EDT; 02:30 EST
    for index, hour in enumerate((1, 2)):
        wall = datetime.combine(day, time(hour, 30))
        got = invoke(space, wall)
        want = (datetime.fromisoformat(literal[case.name][index]) if case.name in literal
                else wall.replace(tzinfo=NY).astimezone(dt_timezone.utc))
        assert got == want and got.utcoffset() == timedelta(0), (case.name, hour, got)
    try:
        invoke(space, datetime.combine(day, time(1, 30), tzinfo=dt_timezone.utc))
    except ValueError:
        return
    raise AssertionError("an aware wall clock must be refused")


def export_window(invoke, case, patch):
    space, day = case.space(), day_of(case)
    start, end = case.bounds
    assert invoke(space, day, day) == (start, end), case.name
    assert (end - start) == timedelta(hours={"spring": 23, "fall": 25}.get(case.name, 24)), case.name
    assert invoke(space, day, day + DAY) == (start, oracle_midnight(day + 2 * DAY)), case.name


def export_journal(invoke, case, patch):
    from apps.payments import accounting_export
    w = member_world(case)
    seen = []
    patch.setattr(accounting_export, "money_rows", lambda space, window, payer_ids=None: (seen.append(window), [])[1])
    start, end = case.bounds
    assert invoke(w.space, case.date, case.date) == [] and seen == [(start, end)], (case.name, seen)


def journal_range(invoke, case, patch):
    from apps.payments.accounting_export import MAX_DAYS
    assert MAX_DAYS == 366  # the length itself: a changed number fails
    from rest_framework.serializers import ValidationError
    from apps.payments import accounting_export
    from apps.payments.views_accounting_export import JournalQuerySerializer
    first = day_of(case)
    for last, ok in ((first + timedelta(days=accounting_export.MAX_DAYS - 1), True), (first + timedelta(days=accounting_export.MAX_DAYS), False),
                     (first - DAY, False), (first, True)):
        try:
            invoke(JournalQuerySerializer(), {"from": first, "to": last})
            got = True
        except ValidationError:
            got = False
        assert got is ok, (case.name, first, last)


def month_of(case, now=None):
    local = (now or case.now).astimezone(NY)
    first = date(local.year, local.month, 1)
    following = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    return oracle_midnight(first), oracle_midnight(following), oracle_midnight(date(following.year + (following.month == 12), following.month % 12 + 1, 1))


def month_bounds(invoke, case, patch):
    space = case.space()
    start, end, after = month_of(case)
    assert invoke(case.now, space) == (start, end), (case.name, "local month, not the deployment month")
    assert invoke(end - EDGE, space) == (start, end) and invoke(end, space) == (end, after), (case.name, "month edge")
    assert invoke(start, space) == (start, end) and invoke(start - EDGE, space)[1] == start, (case.name, "month start")


def month_events(invoke, case, patch):
    from apps.events.models import Event
    from apps.makerspaces import public_page_derived
    w = member_world(case)
    start, end, _ = month_of(case)
    ctx = {type(w.space): w.space}
    for at in (start - EDGE, start, end - EDGE, end):
        fill(Event, ctx, makerspace=w.space, status="published", starts_at=at, ends_at=at + timedelta(hours=1))
    freeze(patch, case.now)
    with mock.patch("apps.separability.registry.runtime_active", lambda name: True), \
            mock.patch("apps.makerspaces.editions.public_surface_available", lambda name: True), \
            mock.patch("apps.events.website_visibility.listed_events", lambda space: Event.objects.filter(makerspace=space)):
        assert invoke(w.space) == 2, case.name  # [start, end): the instant AT the end belongs to the next month
    assert public_page_derived.month_event_count is not None


def resume_instant(invoke, case, patch):
    from apps.makerspaces.membership_freeze import MAX_PAUSE_DAYS
    assert MAX_PAUSE_DAYS == 366  # the length itself: a changed number fails
    from rest_framework.exceptions import ValidationError
    from apps.makerspaces import local_time
    from apps.makerspaces.membership_freeze import MAX_PAUSE_DAYS
    space, day = case.space(), day_of(case)
    start, end = case.bounds
    for at, today, first_ok in ((start - EDGE, day - DAY, start), (start, day, end)):
        freeze_module(patch, local_time, at)
        assert invoke(space, today + DAY, at) == first_ok, (case.name, at)
        for resume_on in (today, today + timedelta(days=MAX_PAUSE_DAYS + 1), "2024-01-01"):
            try:
                invoke(space, resume_on, at)
            except ValidationError:
                continue
            raise AssertionError((case.name, at, resume_on))
        assert invoke(space, today + timedelta(days=MAX_PAUSE_DAYS), at) == oracle_midnight(today + timedelta(days=MAX_PAUSE_DAYS))


def due_freezes(invoke, case, patch):
    from apps.makerspaces.models_membership_freeze import MembershipFreeze
    w = member_world(case)
    _, end, _ = probes(case)
    ctx = {type(w.space): w.space}
    for at, want in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        row = fill(MembershipFreeze, ctx, makerspace=w.space, membership=w.membership, term=w.term, starts_at=end - 3 * DAY, resume_at=end)
        assert (row.pk in {r.pk for r in invoke(w.space.pk, at)}) is want, (case.name, at)
        MembershipFreeze.objects.filter(pk=row.pk).update(status="resumed", resumed_at=end, shifted_seconds=0)


def _notice(**extra):
    return make("apps.notifications.models_notices.SpaceNotice", "starts_at", **extra)


def _notice_end(**extra):
    return make("apps.notifications.models_notices.SpaceNotice", "ends_at", starts_at=lambda t, v: v - DAY, **extra)


def _notice_case(name, model_call):
    from apps.notifications import notices
    operation = key("notifications.notices", name)
    checks = ((_notice(audience="public", ends_at=None), "due_lte", timedelta()), (_notice_end(audience="public"), "live_gt", timedelta()))

    def call(invoke, tenant, at, row):
        with mock.patch.object(notices, "board_on", lambda space: True):  # the module/feature switch is not the subject here
            return model_call(invoke, tenant, at)
    return operation, liveness(operation, checks, call, scoped=True)


def _live_q(invoke, tenant, at):
    from apps.notifications.models_notices import SpaceNotice
    return SpaceNotice.objects.filter(makerspace=tenant.space).filter(invoke(at))


NOTICE_CASES = dict((
    _notice_case("live_q", _live_q),
    _notice_case("public_notices", lambda invoke, tenant, at: invoke(tenant.space, at)),
    _notice_case("member_notices", lambda invoke, tenant, at: invoke(tenant.space, tenant.member, at)),
    _notice_case("readable_live", lambda invoke, tenant, at: invoke(tenant.space, at)),
))


def notice_status(invoke, case, patch):
    _, end, _ = probes(case)
    serializer = type("S", (), {})()
    serializer.context = {"now": end, "space": case.space()}
    for starts, ends, now, want in ((end, None, end - EDGE, "scheduled"), (end, None, end, "live"), (end - DAY, end, end - EDGE, "live"),
                                    (end - DAY, end, end, "ended"), (end - DAY, end, end + EDGE, "ended")):
        serializer.context["now"] = now
        assert invoke(serializer, NS(removed_at=None, starts_at=starts, ends_at=ends)) == want, (case.name, starts, ends, now)
    assert invoke(serializer, NS(removed_at=end, starts_at=end - DAY, ends_at=None)) == "removed"


def notice_local(invoke, case, patch):
    start, _, _ = probes(case)
    serializer = type("S", (), {})()
    serializer.context = {"space": case.space()}
    assert invoke(serializer, None) is None
    for at in (start - EDGE, start):
        assert invoke(serializer, at) == at.astimezone(NY).strftime("%Y-%m-%dT%H:%M"), (case.name, at)
    assert invoke(serializer, start) .endswith("T00:00"), case.name


def _k(module, name):
    return key(_M + module, name)


_S = "notifications.serializers_notices"
CASES = {
    _k("local_time", "local_wall_to_utc"): callable_case(_k("local_time", "local_wall_to_utc"), wall_to_utc),
    key("payments.accounting_export", "date_window"): callable_case(key("payments.accounting_export", "date_window"), export_window),
    key("payments.accounting_export", "build_journal"): callable_case(key("payments.accounting_export", "build_journal"), export_journal),
    key("payments.views_accounting_export", "JournalQuerySerializer.validate"): callable_case(
        key("payments.views_accounting_export", "JournalQuerySerializer.validate"), journal_range),
    _k("public_page_live_counts", "month_bounds"): callable_case(_k("public_page_live_counts", "month_bounds"), month_bounds),
    _k("public_page_derived", "month_event_count"): callable_case(_k("public_page_derived", "month_event_count"), month_events),
    _k("membership_freeze_services", "_resume_instant"): callable_case(_k("membership_freeze_services", "_resume_instant"), resume_instant),
    _k("membership_freeze_services", "due_freezes"): callable_case(_k("membership_freeze_services", "due_freezes"), due_freezes),
    key(_S, "SpaceNoticeStaffSerializer.get_status"): callable_case(key(_S, "SpaceNoticeStaffSerializer.get_status"), notice_status),
    key(_S, "SpaceNoticeStaffSerializer._local"): callable_case(key(_S, "SpaceNoticeStaffSerializer._local"), notice_local),
    **NOTICE_CASES,
}
DATABASE_CASES = {name for name in CASES if name not in {
    _k("local_time", "local_wall_to_utc"), key("payments.accounting_export", "date_window"),
    key("payments.views_accounting_export", "JournalQuerySerializer.validate"), _k("public_page_live_counts", "month_bounds"),
    _k("membership_freeze_services", "_resume_instant"), key(_S, "SpaceNoticeStaffSerializer.get_status"),
    key(_S, "SpaceNoticeStaffSerializer._local")}}
