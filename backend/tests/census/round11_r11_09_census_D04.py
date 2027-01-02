"""Round 11 round-11 shard 09 (decision 832): guest-pass issuing windows, the rolling visit count, sponsor tenure and live presence.

* ``guest_pass_issue.issue_staff_pass`` / ``issue_event_pass`` / ``guest_pass_day.sell_day_pass``  a day pass belongs to the space's LOCAL calendar
  day: issued at ``end - 1us`` it is the scenario day's pass (``pass_date`` = that day, ending at the next local midnight), issued AT ``end`` it is
  the next day's - never the UTC date. The event pass takes its ``pass_date`` from the local date of ``valid_from``.
* ``guest_pass_queries.visit_summary``  visits count over a rolling ``now - 30 d`` (ELAPSED days, inclusive: the pass at exactly 30 d still counts)
* ``guest_pass_issue._sponsor_membership``  a sponsor needs ``sponsor_min_tenure_days`` of ELAPSED time since activation: allowed AT the instant
* ``member_activity_service._presence``  a presence session is ``active`` only while ``ended_at`` is null and ``expires_at > now`` (strict)
"""
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_mm_world_census_D04 import presence
from tests.census.round11_r5_world_census_D04 import freeze, liveness, make, tenants
from tests.census.round11_r8_world_census_D04 import ZERO, new_user
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
THIRTY = timedelta(days=30)
_VISIT = make("apps.makerspaces.models.GuestPass", "valid_from", kind="sponsored", holder=lambda tenant, value: new_user("gv"),
              valid_until=lambda tenant, value: value + DAY, pass_date=lambda tenant, value: value.date())


def _midnight(day):
    return datetime.combine(day, time.min, tzinfo=NY)


def _days(case):
    end = case.bounds[1]
    return ((end - EDGE, case.date), (end, case.date + DAY))


def staff_pass(invoke, case, patch):
    for at, day in _days(case):
        own = tenants(mk_world(case))[0]
        freeze(patch, at)
        row, created = invoke(own.actor, own.space, new_user("gh"), now=at)
        assert created and (row.pass_date, row.valid_from, row.valid_until) == (day, at, _midnight(day + DAY)), (case.name, at)


def event_pass(invoke, case, patch):
    for at, day in _days(case):
        own = tenants(mk_world(case))[0]
        freeze(patch, at)
        row, created = invoke(own.space, new_user("gh"), at, at + 2 * HOUR, issuer=own.actor)
        assert created and row.pass_date == day, (case.name, at)


def day_pass(invoke, case, patch):
    from apps.makerspaces.models import DayPassProduct
    for at, day in _days(case):
        own = tenants(mk_world(case))[0]
        product = fill(DayPassProduct, own.ctx, makerspace=own.space, name="census", is_active=True, amount=Decimal("0"))
        freeze(patch, at)
        row, payment = invoke(own.actor, own.space, new_user("gh"), product, now=at)
        assert payment is None and (row.pass_date, row.valid_from, row.valid_until) == (day, at, _midnight(day + DAY)), (case.name, at)


def _visits(invoke, tenant, at, row):
    return [row.pk] if invoke(row.holder, tenant.space, at)["visits_30d"] else []


def _tenure():
    from apps.makerspaces.models_guest_passes import GuestPassPolicy
    return timedelta(days=GuestPassPolicy._meta.get_field("sponsor_min_tenure_days").default)


def _sponsor(tenant, value):
    from apps.makerspaces.models import MakerspaceMembership
    from tests.fixed_roles.helpers import assign_builtin_roles
    user = new_user("sp")
    membership = assign_builtin_roles(user, tenant.space, "member")
    MakerspaceMembership.objects.filter(pk=membership.pk).update(activated_at=value)
    row = MakerspaceMembership.objects.get(pk=membership.pk)
    row.sponsor = user
    return row


def _allowed(invoke, tenant, at, row):
    from apps.makerspaces.guest_pass_policy import GuestPassError, policy_for
    try:
        invoke(row.sponsor, tenant.space, policy_for(tenant.space), at)
    except GuestPassError:
        return []
    return [row.pk]


def _session(tenant, value):
    return presence(tenant, value - HOUR, value)


def _active(invoke, tenant, at, row):
    return [row.pk] if invoke(tenant.space.pk, tenant.member, at)[0]["active"] else []


_I, _D, _Q, _M = "makerspaces.guest_pass_issue", "makerspaces.guest_pass_day", "makerspaces.guest_pass_queries", "makerspaces.member_activity_service"
CASES = {
    key(_I, "issue_staff_pass"): callable_case(key(_I, "issue_staff_pass"), staff_pass),
    key(_I, "issue_event_pass"): callable_case(key(_I, "issue_event_pass"), event_pass),
    key(_D, "sell_day_pass"): callable_case(key(_D, "sell_day_pass"), day_pass),
    key(_Q, "visit_summary"): liveness(key(_Q, "visit_summary"), ((_VISIT, "live_gte", THIRTY),), _visits, scoped=False),
    key(_I, "_sponsor_membership"): liveness(key(_I, "_sponsor_membership"), ((_sponsor, "due_lte", _tenure),), _allowed, scoped=False),
    key(_M, "_presence"): liveness(key(_M, "_presence"), ((_session, "live_gt", ZERO),), _active, scoped=False),
}
DATABASE_CASES = set(CASES)
