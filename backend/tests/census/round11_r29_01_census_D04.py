"""Round 29 shard 01 (decisions 627, 760, 996): membership list reports and machine grant counters, proved COLUMN by column
(``round11_r26b_world_census_D04.column_case``; the makers are round 27's).

* ``reports_membership_l4_lists.build_membership_win_back``  a lapsed member is listed while the lapse is within 180 ELAPSED days of ``now``
  (``last_end >= now - 180d``, inclusive); a term ending one microsecond earlier is out.
* ``reports_membership_l4_lists.build_membership_breakdown``  tenure buckets from ``(now - joined).days / 365.25``: joined 366 elapsed days ago is
  "1-2 years", one microsecond later in time (365 whole days) is still "under 1 year".
* ``reports_membership_l4_lists.build_member_register`` / ``reports_completeness_people.build_roster_export``  standing is ``ending_soon`` while
  ``ends_at <= now + 30 days`` (inclusive), ``active`` after.
* ``reports_membership_summary.build_membership_monthly_summary``  the PREVIOUS local month (zoneinfo oracle): ``joined`` half-open, members at start / end.
* ``reports_r2_devices._grant_rows``  ``granted_in_period`` / ``revoked_in_period`` are half-open ``[start, end)`` on ``granted_at`` / ``revoked_at``.
"""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from tests.census.round11_mm_world_census_D04 import new_machine
from tests.census.round11_r26b_world_census_D04 import DAY, EDGE, IN, OUT, column_case, fill, key
from tests.census.round11_r27_01_census_D04 import LONG, member_at, plan_of, term
from tests.census.round11_r8_world_census_D04 import new_user  # noqa: F401

NY = ZoneInfo("America/New_York")


def term_ending(tenant, at, i):
    return term(tenant, plan_of(tenant, i), member_at(tenant, at - 4 * LONG), at - 3 * LONG, at)


def joined_at(tenant, at, i):
    return member_at(tenant, at)


def term_starts_long(tenant, at, i):
    """A 60-day term (a 30-day one would end inside a 31-day month and hide the ``members_at_end`` column)."""
    return term(tenant, plan_of(tenant, i), member_at(tenant, at - LONG), at, at + 60 * DAY)


def count_view(name):
    return lambda result: {name: len(result.records)}


def now_call(invoke, tenant, window, case):
    return invoke(tenant.space.pk, now=case.now)


def win_back_probes(case):
    base = case.now - 180 * DAY
    return (base - EDGE, base, base + EDGE, base + 2 * EDGE)


def tenure_probes(case):
    base = case.now - 366 * DAY
    return (base + EDGE, base, base - EDGE, base - 2 * EDGE)


def tenure_view(result):
    counts = {}
    for row in result.records:
        if row["dimension"] == "tenure":
            counts[row["value"]] = row["members"]
    return {"under": counts.get("under 1 year", 0), "one_two": counts.get("1-2 years", 0)}


def standing_view(result):
    counts = {"ending_soon": 0, "active": 0}
    for row in result.records:
        if row["standing"] in counts:
            counts[row["standing"]] += 1
    return counts


def soon_probes(case):
    base = case.now + 30 * DAY
    return (base - EDGE, base, base + EDGE, base + 2 * EDGE)


def previous_month(case):
    local = case.bounds[1].astimezone(NY) + 40 * DAY
    first = datetime.combine(local.date().replace(day=1), time(0), tzinfo=NY)
    start = datetime.combine((first - relativedelta(months=1)).date(), time(0), tzinfo=NY)
    return local.astimezone(UTC), start.astimezone(UTC), first.astimezone(UTC)


def month_probes(case):
    _, start, end = previous_month(case)
    return (start - EDGE, start, end - EDGE, end)


def month_call(invoke, tenant, window, case):
    return invoke(tenant.space.pk, now=previous_month(case)[0])


def month_view(result):
    values = {row["metric"]: row["value"] for row in result.records}
    return {name: values[name] for name in ("joined", "members_at_start", "members_at_end")}


def grant(tenant, at, i, **columns):
    from apps.machines.models import MachineAccessGrant
    machine = new_machine(tenant.space, f"r29g{i}")[1]
    return fill(MachineAccessGrant, tenant.ctx, makerspace=tenant.space, member=tenant.member, machine=machine, **columns)


def granted(tenant, at, i):
    return grant(tenant, at, i, granted_at=at)


def revoked(tenant, at, i):
    return grant(tenant, at, i, granted_at=at - 2 * DAY, revoked_at=at)


def grants_call(invoke, tenant, window, case):
    return invoke(tenant.space, *case.bounds)


def grants_view(result):
    return dict(result)


_L, _P, _S, _D = "operations.reports_membership_l4_lists", "operations.reports_completeness_people", "operations.reports_membership_summary", "operations.reports_r2_devices"
_win, _breakdown, _register = key(_L, "build_membership_win_back"), key(_L, "build_membership_breakdown"), key(_L, "build_member_register")
_roster, _summary, _grants = key(_P, "build_roster_export"), key(_S, "build_membership_monthly_summary"), key(_D, "_grant_rows")
SOON = ((term_ending, {"ending_soon": (IN, IN, OUT, OUT), "active": (OUT, OUT, IN, IN)}),)
CASES = {
    _win: column_case(_win, now_call, count_view("rows"), ((term_ending, {"rows": (OUT, IN, IN, IN)}),), win_back_probes, calendar=False),
    _breakdown: column_case(_breakdown, now_call, tenure_view, ((joined_at, {"under": (IN, OUT, OUT, OUT), "one_two": (OUT, IN, IN, IN)}),), tenure_probes, calendar=False),
    _register: column_case(_register, now_call, standing_view, SOON, soon_probes, calendar=False),
    _roster: column_case(_roster, now_call, standing_view, SOON, soon_probes, calendar=False),
    _summary: column_case(_summary, month_call, month_view,
                          ((term_starts_long, {"joined": (OUT, IN, IN, OUT), "members_at_start": (IN, OUT, OUT, OUT), "members_at_end": (IN, IN, IN, OUT)}),), month_probes, calendar=False),
    _grants: column_case(_grants, grants_call, grants_view,
                         ((granted, {"granted_in_period": (OUT, IN, IN, OUT)}), (revoked, {"revoked_in_period": (OUT, IN, IN, OUT)})), calendar=False),
}
DATABASE_CASES = set(CASES)
