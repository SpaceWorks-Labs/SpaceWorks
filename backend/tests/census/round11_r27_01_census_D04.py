"""Round 27 shard 01 (decisions 627, 760, 996): membership term reports proved COLUMN by column (``round11_r26b_world_census_D04.column_case``).

Each persisted row is created at ``start-1us`` / ``start`` / ``end-1us`` / ``end`` of the New York scenario day (or around the ``now`` / anniversary the
report is asked about) and each column must change exactly as its stated rule says (an instant comparison, never read back from the product).

* ``reports_membership_l4_terms.coverage``    a span exists when ``starts_at <= now``; it is LAPSED once ``end + grace <= now`` (plan grace 0), else open
* ``reports_membership_l4_terms.build_membership_bridge``  per local day ``[left, right)``: ``joined`` / ``lapsed`` / ``revoked`` are half-open on the span
  boundary, ``start`` / ``end`` count spans covering ``left - 1us`` / ``right - 1us`` (``start <= instant < end``)
* ``reports_membership_revenue.build_membership_revenue``  ``churned_members`` (coverage end in ``[left, right)``), ``reactivated_members`` (a second
  coverage stretch starting in ``[left, right)``), ``recurring_members`` (live at ``right - 1us``)
* ``reports_membership_revenue._space_rows`` is the same computation, reached through the builder
* ``reports_retention.build_member_retention``  eligible/retained when the local 3-month anniversary ``<= now`` (``observed``); churned when a closing
  ``<= observed``
"""
from datetime import UTC, timedelta
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from tests.census.round11_r26b_world_census_D04 import DAY, EDGE, IN, OUT, column_case, fill, key, stamp
from tests.census.round11_r26b_01_census_D04 import membership

NY = ZoneInfo("America/New_York")
LONG = timedelta(days=90)


def plan_of(tenant, i, amount=10, interval="monthly"):
    from apps.makerspaces.models import MembershipPlan
    return MembershipPlan.objects.create(makerspace=tenant.space, name=f"Census r27 {interval} {i}", interval=interval, amount=amount, renewal_grace_days=0)


def term(tenant, plan, row, starts, ends, **extra):
    from apps.makerspaces.models import MembershipTerm
    return fill(MembershipTerm, tenant.ctx, membership=row, plan=plan, starts_at=starts, ends_at=ends, **extra)


def member_at(tenant, since, **columns):
    return membership(tenant, **{"status": "active", "created_at": since, "activated_at": since, **columns})


def term_ends(tenant, at, i):
    return term(tenant, plan_of(tenant, i), member_at(tenant, at - LONG), at - 30 * DAY, at)


def term_starts(tenant, at, i):
    return term(tenant, plan_of(tenant, i), member_at(tenant, at - LONG), at, at + 30 * DAY)


def revoked_inside(tenant, at, i):
    row = member_at(tenant, at - LONG, status="revoked", revoked_at=at)
    return term(tenant, plan_of(tenant, i), row, at - 30 * DAY, at + 30 * DAY)


def gap_then_return(tenant, at, i):
    plan = plan_of(tenant, i)
    row = member_at(tenant, at - LONG)
    term(tenant, plan, row, at - 60 * DAY, at - 30 * DAY)
    return term(tenant, plan, row, at, at + 30 * DAY)


def around_now(case):
    return (case.now - EDGE, case.now, case.now + EDGE, case.now + 2 * EDGE)


def coverage_view(result):
    spans = [span for rows in result.values() for span in rows]
    return {"spans": len(spans), "lapsed": sum(span[2] == "lapsed" for span in spans), "open": sum(span[1] is None for span in spans)}


def coverage_call(invoke, tenant, window, case):
    return invoke(tenant.space, case.now)


def late(case):
    return case.bounds[1] + 2 * DAY


def bridge_call(invoke, tenant, window, case):
    return invoke(tenant.space.pk, date_range=window, grain="day", now=late(case))


def bridge_view(result):
    assert len(result.records) == 1, result.records
    return dict(result.records[0])


def revenue_call(invoke, tenant, window, case):
    return invoke(tenant.space.pk, date_range=window, grain="day", now=late(case))


def revenue_view(result):
    totals = {"recurring_members": 0, "churned_members": 0, "reactivated_members": 0}
    for record in result.records:
        for column in totals:
            totals[column] += record[column]
    return totals


def anniversary_probes(case):
    base = (case.bounds[1].astimezone(NY) - relativedelta(months=3)).astimezone(UTC)
    return (base - EDGE, base, base + EDGE, base + 2 * EDGE)


def retention_call(invoke, tenant, window, case):
    return invoke(tenant.space.pk, months=3, now=case.bounds[1])


def retention_view(result):
    totals = {"eligible_members": 0, "retained_members": 0, "churned_members": 0}
    for record in result.records:
        for column in totals:
            totals[column] += record[column]
    return totals


def joined_then(tenant, at, i):
    return member_at(tenant, at)


def closed_at(tenant, at, i):
    return membership(tenant, status="revoked", created_at=at - 2 * DAY, activated_at=at - 2 * DAY, revoked_at=at)


def closed_probes(case):
    return (case.bounds[1] - EDGE, case.bounds[1], case.bounds[1] + EDGE, case.bounds[1] + 2 * EDGE)


_T, _R, _E = "operations.reports_membership_l4_terms", "operations.reports_membership_revenue", "operations.reports_retention"
_cover = key(_T, "coverage")
_bridge = key(_T, "build_membership_bridge")
_revenue = key(_R, "build_membership_revenue")
_retention = key(_E, "build_member_retention")
CASES = {
    _cover: column_case(_cover, coverage_call, coverage_view,
                        ((term_ends, {"spans": (IN,) * 4, "lapsed": (IN, IN, OUT, OUT), "open": (OUT, OUT, IN, IN)}),
                         (term_starts, {"spans": (IN, IN, OUT, OUT), "lapsed": (OUT,) * 4, "open": (IN, IN, OUT, OUT)})),
                        around_now, calendar=False),
    _bridge: column_case(_bridge, bridge_call, bridge_view,
                         ((term_starts, {"joined": (OUT, IN, IN, OUT), "start": (IN, OUT, OUT, OUT), "end": (IN, IN, IN, OUT), "lapsed": (OUT,) * 4}),
                          (term_ends, {"joined": (OUT,) * 4, "lapsed": (OUT, IN, IN, OUT), "start": (OUT, IN, IN, IN), "end": (OUT, OUT, OUT, IN)}),
                          (revoked_inside, {"revoked": (OUT, IN, IN, OUT), "start": (OUT, IN, IN, IN), "end": (OUT, OUT, OUT, IN)}))),
    _revenue: column_case(_revenue, revenue_call, revenue_view,
                          ((term_ends, {"churned_members": (OUT, IN, IN, OUT), "recurring_members": (OUT, OUT, OUT, IN), "reactivated_members": (OUT,) * 4}),
                           (gap_then_return, {"reactivated_members": (OUT, IN, IN, OUT), "churned_members": (OUT,) * 4}))),
    _retention: column_case(_retention, retention_call, retention_view,
                            ((joined_then, {"eligible_members": (IN, IN, OUT, OUT), "retained_members": (IN, IN, OUT, OUT)}),),
                            anniversary_probes, calendar=False),
}
DATABASE_CASES = set(CASES)
