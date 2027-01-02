"""Round 26B shard 01 (decisions 627, 760, 996): the cumulative membership reports, proved COLUMN by column (see ``round11_r26b_world_census_D04``).

Round 24B recorded these as "the half-open differential does not apply" because ``active_members`` moves at ``start - 1us``. That is true of the whole
output, not of a column: each column has its own stated rule and is asserted against it with a persisted membership created at ``start-1us`` /
``start`` / ``end-1us`` / ``end`` of the New York scenario day.

* ``reports_membership_growth.build_membership_growth``  per local period ``[start, end)``: ``new_members`` (creation instant), ``activated_members`` (interval
  opening), ``revoked_members`` (interval closing) are half-open on the instant; ``active_members`` is cumulative: a membership counts when its interval
  contains ``end - 1us`` (an open interval that began before ``end``; an interval that closed AT ``end`` is still counted, one that closed at ``end - 1us`` is not)
* ``reports_renewal_forecast.build_renewal_forecast``  the ``now`` the caller passes is the clock: a current term counts in horizon ``H`` when
  ``now < ends_at <= now + H days`` (ELAPSED days, strict at ``now``, inclusive at the horizon)
"""
from tests.census.round11_r26b_world_census_D04 import DAY, EDGE, HOUR, IN, OUT, column_case, fill, key, stamp
from tests.census.round11_r8_world_census_D04 import new_user


def membership(tenant, **columns):
    from apps.makerspaces.models import MakerspaceMembership
    from tests.fixed_roles.helpers import assign_builtin_roles
    given = assign_builtin_roles(new_user(), tenant.space, "member")
    return stamp(MakerspaceMembership.objects.get(pk=given.pk), **columns)


def joined(tenant, at, i):
    return membership(tenant, created_at=at, activated_at=at)


def revoked(tenant, at, i):
    return membership(tenant, created_at=at - 2 * HOUR, activated_at=at - 2 * HOUR, status="revoked", revoked_at=at)


def growth_view(result):
    assert len(result.records) == 1, result.records
    return dict(result.records[0])


def growth_call(invoke, tenant, window, case):
    return invoke(tenant.space.pk, date_range=window, grain="day")


GROWTH = (
    (joined, {"new_members": (OUT, IN, IN, OUT), "activated_members": (OUT, IN, IN, OUT),
              "revoked_members": (OUT, OUT, OUT, OUT), "active_members": (IN, IN, IN, OUT)}),
    (revoked, {"new_members": (OUT, OUT, IN, IN), "activated_members": (OUT, OUT, IN, IN),
               "revoked_members": (OUT, IN, IN, OUT), "active_members": (OUT, OUT, OUT, IN)}),
)


def forecast_probes(case):
    now = case.now
    return (now, now + EDGE, now + 30 * DAY, now + 30 * DAY + EDGE)


def forecast_call(invoke, tenant, window, case):
    return invoke(tenant.space.pk, now=case.now)


def forecast_view(result):
    counts = {}
    for record in result.records:
        counts[record["horizon_days"]] = counts.get(record["horizon_days"], 0) + record["terms_ending"]
    return counts


def term_ending(tenant, at, i):
    from apps.makerspaces.models import MembershipPlan, MembershipTerm
    plan = MembershipPlan.objects.create(makerspace=tenant.space, name="Census r26b " + str(i), interval="monthly", amount=0)
    row = membership(tenant, status="active")
    return fill(MembershipTerm, tenant.ctx, membership=row, plan=plan, starts_at=at - DAY, ends_at=at)


_G, _F = "operations.reports_membership_growth", "operations.reports_renewal_forecast"
CASES = {
    key(_G, "build_membership_growth"): column_case(key(_G, "build_membership_growth"), growth_call, growth_view, GROWTH),
    key(_F, "build_renewal_forecast"): column_case(key(_F, "build_renewal_forecast"), forecast_call, forecast_view,
                                                  ((term_ending, {30: (OUT, IN, IN, OUT), 60: (OUT, IN, IN, IN), 90: (OUT, IN, IN, IN)}),),
                                                  forecast_probes, calendar=False),
}
DATABASE_CASES = set(CASES)
