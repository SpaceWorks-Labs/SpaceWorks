"""Round 11 round-10 shard 02 (decision 832): membership terms and invite links - ONE membership world, many rows.

* ``MembershipTerm.is_lifetime``  a term is lifetime when ``ends_at >= 9000-01-01 UTC`` (an absolute instant, not a day)
* ``membership_renewal_desk.extend``  ``days`` adds an ABSOLUTE ``timedelta`` to the end; ``until`` ends at the space's
  LOCAL midnight after that day (23/25 h days), and an ``until`` not after the current end is refused
* ``membership_import_accept._open_term``  an imported ``ends_on`` becomes the local end-of-day instant; a term already over
  at ``now`` (``ends_at <= now``) is stored as expired
* ``reports_membership_l4_lists.build_membership_expiry_calendar``  terms ending in each local-Monday week ``[left, right)``
* ``membership_invite_links.peek`` / ``redeem_locked`` / ``create_link``  a link is live while ``expires_at > now``
"""
from datetime import datetime, time, timedelta
from types import SimpleNamespace as NS
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.round11_r8_world_census_D04 import ZERO, liveness, term_of_new_member
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)
LIFE = "apps/makerspaces/models_membership_terms.py::MembershipTerm.is_lifetime"


def _midnight(day):
    return datetime.combine(day, time.min, tzinfo=NY)


def lifetime(case, patch):
    from apps.makerspaces.models_membership_terms import LIFETIME_ENDS_AT, MembershipTerm

    def term(ends_at, plan_type="monthly"):
        return MembershipTerm(plan_type=plan_type, ends_at=ends_at)

    assert term(LIFETIME_ENDS_AT).is_lifetime is True
    assert term(LIFETIME_ENDS_AT - timedelta(microseconds=1)).is_lifetime is False
    assert term(LIFETIME_ENDS_AT + DAY).is_lifetime is True
    assert term(case.bounds[1]).is_lifetime is False
    assert term(case.bounds[1], "lifetime").is_lifetime is True


def extend_desk(invoke, case, patch):
    from rest_framework.exceptions import ValidationError
    own = tenants(mk_world(case))[0]
    start, end = case.bounds
    freeze(patch, case.now)
    term = term_of_new_member(own, start, ends=True)
    membership = term.membership_row
    assert invoke(own.actor, membership, reason="census", days=1).ends_at == start + DAY  # absolute 24 h
    term.refresh_from_db()
    until = invoke(own.actor, membership, reason="census", until=case.date + DAY)
    assert until.ends_at == _midnight(case.date + 2 * DAY)  # local midnight after the day, never UTC
    for bad in ({"until": case.date - 3 * DAY}, {"days": 0}, {"days": 3651}, {}):
        try:
            invoke(own.actor, membership, reason="census", **bad)
        except ValidationError:
            continue
        raise AssertionError(("accepted", bad))


def send_reminders(invoke, case, patch):
    from apps.audit import services as audit_services
    own = tenants(mk_world(case))[0]
    start, end = case.bounds
    box = [case.now]

    class Clock(datetime):  # ``audit.record`` stamps ``datetime.now(UTC)``, which the frozen ``timezone.now`` never reaches
        @classmethod
        def now(cls, tz=None):
            return box[0] if tz is None else box[0].astimezone(tz)

    patch.setattr(audit_services, "datetime", Clock)
    freeze(patch, case.now)
    soon = term_of_new_member(own, case.now + 5 * DAY, ends=True).membership_row
    assert invoke(own.actor, own.space, [soon.pk], now=case.now) == {"sent": [soon.pk], "skipped": []}, case.name
    box[0] = end - EDGE
    freeze(patch, box[0])  # the same LOCAL day: the audit row written above is inside [start, end)
    assert invoke(own.actor, own.space, [soon.pk], now=box[0]) == {"sent": [], "skipped": [soon.pk]}, case.name
    box[0] = end
    freeze(patch, end)  # the next local day (the UTC date can still be the same): a new reminder
    assert invoke(own.actor, own.space, [soon.pk], now=end) == {"sent": [soon.pk], "skipped": []}, case.name
    assert invoke(own.actor, own.space, [0], now=end) == {"sent": [], "skipped": [0]}  # not in the worklist


def _imported(plan, starts_on, ends_on):
    return NS(plan=plan, starts_on=starts_on, ends_on=ends_on)


def open_term(invoke, case, patch):
    own = tenants(mk_world(case))[0]
    start, end = case.bounds
    from apps.makerspaces.models import MakerspaceMembership
    from tests.census.round11_r8_world_census_D04 import new_user
    from tests.fixed_roles.helpers import assign_builtin_roles
    plan = own.world.plan
    for at, opens in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        freeze(patch, at)
        member = new_user()
        membership = MakerspaceMembership.objects.get(pk=assign_builtin_roles(member, own.space, "member").pk)
        term = invoke(member, membership, _imported(plan, case.date, case.date), own.space)
        assert term.status == ("active" if opens else "expired"), (case.name, at)
        assert term.starts_at == start and term.ends_at == end, case.name


def expiry_calendar(invoke, case, patch):
    own = tenants(mk_world(case))[0]
    start = case.bounds[0]
    monday = case.date - timedelta(days=case.date.weekday())
    first, second = _midnight(monday + 7 * DAY), _midnight(monday + 14 * DAY)
    # a week is (Monday 00:00, next Monday 00:00]: ends_at is exclusive, so Monday 00:00 itself closes the week before
    for ends in (first - EDGE, first, first + EDGE, second):
        term_of_new_member(own, ends, ends=True)
    rows = invoke(own.space.pk, now=case.now, actor=own.actor).records
    weeks = {}
    for row in rows:
        weeks[row["week_start"]] = weeks.get(row["week_start"], 0) + row["terms_ending"]
    expect = {(monday + 7 * DAY * k).isoformat(): count for k, count in ((0, 2), (1, 2))}
    # the world's own member holds a term that ends at the scenario day's end (the next local midnight)
    own_week = case.date - timedelta(days=case.date.weekday())  # midnight closes the day before it
    expect[own_week.isoformat()] = expect.get(own_week.isoformat(), 0) + 1
    assert {week: n for week, n in weeks.items() if n} == expect, (case.name, weeks)
    assert len(weeks) >= 13 and start


def _link(tenant, value):
    from apps.makerspaces.membership_invite_links import code_digest
    from apps.makerspaces.models_membership_invites import MembershipInviteLink
    code = "census-" + uuid4().hex
    row = MembershipInviteLink.objects.create(makerspace=tenant.space, code_digest=code_digest(code),
                                              expires_at=value, max_uses=5)
    row.code = code
    return row


def _tried(call):
    from rest_framework.exceptions import NotFound
    try:
        return call()
    except NotFound:
        return None


def _peek(invoke, tenant, at, row):
    return [row.pk] if _tried(lambda: invoke(tenant.space, row.code)) else []


def _redeem(invoke, tenant, at, row):
    return [row.pk] if _tried(lambda: invoke(tenant.space, row.code, actor=tenant.actor)) else []


def _future(tenant, value):
    return NS(pk=1, expires=value)


def _create(invoke, tenant, at, row):
    from rest_framework.exceptions import ValidationError
    try:
        invoke(tenant.actor, tenant.space, expires_at=row.expires)
    except ValidationError:
        return []
    return [row.pk]


_LINKS = "makerspaces.membership_invite_links"
CASES = {
    LIFE: lifetime,
    key("makerspaces.membership_renewal_desk", "extend"): callable_case(
        key("makerspaces.membership_renewal_desk", "extend"), extend_desk),
    key("makerspaces.membership_renewal_desk", "send_reminders"): callable_case(
        key("makerspaces.membership_renewal_desk", "send_reminders"), send_reminders),
    key("makerspaces.membership_import_accept", "_open_term"): callable_case(
        key("makerspaces.membership_import_accept", "_open_term"), open_term),
    key("operations.reports_membership_l4_lists", "build_membership_expiry_calendar"): callable_case(
        key("operations.reports_membership_l4_lists", "build_membership_expiry_calendar"), expiry_calendar),
    key(_LINKS, "peek"): liveness(key(_LINKS, "peek"), ((_link, "live_gt", ZERO),), _peek, scoped=False),
    key(_LINKS, "redeem_locked"): liveness(
        key(_LINKS, "redeem_locked"), ((_link, "live_gt", ZERO),), _redeem, scoped=False, per_probe=True),
    key(_LINKS, "create_link"): liveness(
        key(_LINKS, "create_link"), ((_future, "live_gt", ZERO),), _create, scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES) - {LIFE}
