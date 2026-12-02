"""Round 32 lane B shard 10 (decisions 627, 760, 1016): organization invitations.

World: ``tests/organizations/test_governance_invitations.setup_manager`` (an organization and a governor who holds the actions they delegate).

* ``organizations.services_invitations.create_invitation``  the invitation expires exactly ``expires_in_days`` ELAPSED days after the call (24 h days, not local days), for 1 and 7 days; the audit
  entry records the same instant.
* ``makerspaces.membership_self_service.leave_makerspace``  a member leaving stamps ``renewal_cancelled_at`` with the call instant (``mk_world`` member, New York space).
* ``makerspaces.membership_plan_services.create_term``  a fixed-end plan's term ends at the END of the plan's LOCAL end date (``local_day_bounds``): started at the local start of the scenario
  day it ends at the next local midnight (23 h / 25 h days on the DST scenarios).
"""
from datetime import timedelta

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key


def invite(case, patch):
    from apps.accounts import rbac
    from apps.audit.models import AuditLog
    from apps.organizations import governance
    from apps.organizations.services_invitations import create_invitation
    from tests.organizations.test_governance_invitations import setup_manager
    org, actor = setup_manager()
    freeze(patch, case.now)
    for days in (1, 7):
        row, _token = create_invitation(org, actor=actor, governance_actions=[governance.MANAGE_ORGANIZATION_PROFILE],
                                        granted_actions=[rbac.Action.MANAGE_EVENTS], expires_in_days=days)
        assert row.expires_at == case.now + timedelta(days=days), (case.name, days, row.expires_at)
        audit = AuditLog.objects.filter(action="organization.invitation_created", target_id=str(row.pk)).get()
        assert audit.meta["expires_at"] == (case.now + timedelta(days=days)).isoformat(), (case.name, days)


def leave(case, patch):
    from apps.makerspaces.membership_self_service import leave_makerspace
    from apps.makerspaces.models import MakerspaceMembership
    from tests.census.round11_mk_world_census_D04 import mk_world
    world = mk_world(case)
    freeze(patch, case.now)
    leave_makerspace(world.member, world.space.pk, "moving away")
    row = MakerspaceMembership.objects.get(makerspace=world.space, user=world.member)
    assert row.renewal_cancelled_at == case.now, (case.name, row.renewal_cancelled_at)


def term(case, patch):
    from apps.makerspaces.membership_plan_services import create_term
    from apps.makerspaces.models import MembershipPlan
    from tests.census.round11_mk_world_census_D04 import mk_world
    world = mk_world(case)
    plan = MembershipPlan.objects.create(makerspace=world.space, name="Fixed end", interval="monthly", amount=0,
                                         plan_type="fixed_end", fixed_end_date=case.date)
    freeze(patch, case.now)
    start, end = case.bounds
    row = create_term(world.actor, world.term.membership, plan, starts_at=start)
    assert (row.starts_at, row.ends_at) == (start, end), (case.name, row.starts_at, row.ends_at)


CASES = {key("makerspaces.membership_plan_services", "create_term"): term,
         key("organizations.services_invitations", "create_invitation"): invite,
         key("makerspaces.membership_self_service", "leave_makerspace"): leave}
DATABASE_CASES = set(CASES)
