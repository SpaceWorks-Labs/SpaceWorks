"""Round 32 lane B shard 08 (decisions 627, 760, 223, 1016): guest-pass sponsor rules and the platform health pass-through.

World: ``mk_world`` (New York space, member = sponsor) with ``membership.guest_passes`` on.

* ``guest_pass_issue.issue_sponsored_pass``  the sponsor needs ``min_tenure_days`` of membership (exactly the tenure is enough, one microsecond short is refused) and the pass
  runs from the call to the end of the space's LOCAL day (``valid_until`` = the next local midnight; at that midnight it is the following day's end).
* ``views_guest_passes._probe_sponsor``  the same tenure edge, and a live pass counts toward the concurrent cap only while ``valid_until > now``.
* ``member_allowances.member_allowances``  the guest-pass meter counts a live sponsored pass only while ``valid_until > now`` (strict).
* ``space_controls.health.problems``  hands every tenant-scope check the one call instant (``now``) and nothing else time-shaped.
"""
from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest

from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import ZERO, freeze, liveness
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)


def sponsor_world(case, **policy):
    from apps.makerspaces.guest_pass_policy import policy_for
    from apps.makerspaces.models import GuestPassPolicy
    from tests.makerspaces.l4_helpers import features_on
    world = mk_world(case)
    features_on(world.space, "guest_passes")
    world.space.refresh_from_db()
    GuestPassPolicy.objects.update_or_create(makerspace=world.space, defaults={"sponsor_must_be_present": False, **policy})
    return world, policy_for(world.space)


def activated(world, at):
    from apps.makerspaces.models import MakerspaceMembership
    MakerspaceMembership.objects.filter(makerspace=world.space, user=world.member).update(activated_at=at)


def local_midnight(day):
    return datetime.combine(day, time(0), NY).astimezone(UTC)


def issue(case, patch):
    from apps.accounts.models import User
    from apps.makerspaces.guest_pass_policy import GuestPassError
    from apps.makerspaces.guest_pass_issue import issue_sponsored_pass
    world, policy = sponsor_world(case)
    tenure = timedelta(days=policy.sponsor_min_tenure_days)
    end = case.bounds[1]
    guest = User.objects.create_user(username="r32b-g-" + case.name, email=f"r32b-g-{case.name}@example.test")
    freeze(patch, end - EDGE)
    activated(world, end - EDGE - tenure + EDGE)
    with pytest.raises(GuestPassError) as refusal:
        issue_sponsored_pass(world.member, world.space, guest, now=end - EDGE)
    assert refusal.value.error_code == "sponsor_tenure", case.name
    activated(world, end - EDGE - tenure)
    row, created = issue_sponsored_pass(world.member, world.space, guest, now=end - EDGE)
    assert created and (row.valid_from, row.valid_until) == (end - EDGE, end), (case.name, row.valid_from, row.valid_until)
    other = User.objects.create_user(username="r32b-h-" + case.name, email=f"r32b-h-{case.name}@example.test")
    freeze(patch, end)
    row, _ = issue_sponsored_pass(world.member, world.space, other, now=end)
    assert (row.valid_from, row.valid_until) == (end, local_midnight(case.date + 2 * DAY)), (case.name, row.valid_from, row.valid_until)


def probe(case, patch):
    from apps.makerspaces.guest_pass_policy import GuestPassError
    from apps.makerspaces.models_guest_passes import GuestPass
    from apps.makerspaces.views_guest_passes import _probe_sponsor
    world, policy = sponsor_world(case, max_concurrent_guests_per_sponsor=1)
    tenure = timedelta(days=policy.sponsor_min_tenure_days)
    freeze(patch, case.now)
    activated(world, case.now - tenure + EDGE)
    with pytest.raises(GuestPassError) as refusal:
        _probe_sponsor(world.member, world.space)
    assert refusal.value.error_code == "sponsor_tenure", case.name
    activated(world, case.now - tenure)
    _probe_sponsor(world.member, world.space)  # tenure met exactly, no live guest yet
    held = fill(GuestPass, world.ctx, makerspace=world.space, sponsor=world.member, status="issued", valid_from=case.now - DAY, valid_until=case.now)
    _probe_sponsor(world.member, world.space)  # valid_until == now: no longer live
    type(held).objects.filter(pk=held.pk).update(valid_until=case.now + EDGE)
    with pytest.raises(GuestPassError) as refusal:
        _probe_sponsor(world.member, world.space)
    assert refusal.value.error_code == "sponsor_limit", case.name


def problems(case, patch):
    from apps.operations import platform_checks, platform_dashboard
    from apps.space_controls.health import problems as run
    world = mk_world(case)
    seen = []
    check = NS(scope="tenant", key="r32b", evaluate=lambda context, now: seen.append(now) or [])
    skipped = NS(scope="platform", key="r32b-platform", evaluate=lambda context, now: seen.append("platform"))
    patch.setattr(platform_checks, "PROBLEM_CHECKS", (check, skipped))
    patch.setattr(platform_dashboard, "tenant_check_context", lambda space, key: None)
    freeze(patch, case.now)
    assert run(world.space) == [], case.name
    assert seen == [case.now], (case.name, seen)


def live_pass(tenant, value):
    from apps.makerspaces.models_guest_passes import GuestPass
    return fill(GuestPass, tenant.ctx, makerspace=tenant.space, sponsor=tenant.member, status="issued", valid_from=value - DAY, valid_until=value)


def allowance_call(invoke, tenant, at, row):
    from apps.makerspaces.models import MakerspaceMembership
    from tests.makerspaces.l4_helpers import features_on
    features_on(tenant.space, "guest_passes")
    membership = MakerspaceMembership.objects.select_related("makerspace", "user").get(makerspace=tenant.space, user=tenant.member)
    return invoke(membership)["guest_passes"]["used"]


_ALLOW = key("makerspaces.member_allowances", "member_allowances")
CASES = {
    _ALLOW: liveness(_ALLOW, ((live_pass, "live_gt", ZERO),), allowance_call, scoped=False, flag=True),
    key("makerspaces.guest_pass_issue", "issue_sponsored_pass"): issue,
    key("makerspaces.views_guest_passes", "_probe_sponsor"): probe,
    key("space_controls.health", "problems"): problems,
}
DATABASE_CASES = set(CASES)
