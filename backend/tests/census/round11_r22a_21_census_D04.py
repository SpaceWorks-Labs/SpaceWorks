"""Round 22A shard 21 (decisions 627, 760, 898): credential revocation stamps, merge loser revocation and account deletion retention.

* ``credential_revocation._revoke`` / ``revoke_account_sessions``  every revoked row is stamped with the SAME clock; session revocation leaves open staff invitations alone, full revocation revokes them
* ``account_merge_walk.revoke_loser``   a loser row with ``revoked_at`` is stamped with the given clock and an earlier revocation is kept
* ``account_deletion._attempt``         deletion needs a re-authentication inside ``[now - 10 min, now]`` (both ends inclusive) and the purge date is ``ACCOUNT_DELETION_RETENTION_DAYS`` ELAPSED days after the clock
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.conf import settings

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze, reauth_world
from tests.census.scenarios_census_D04 import key


def _invitation(world, user):
    from apps.accounts.models_staff_invitations import StaffInvitation
    from apps.makerspaces.models import MakerspaceRole
    role = MakerspaceRole.objects.filter(makerspace=world.space).first()
    return fill(StaffInvitation, world.ctx, account=user, makerspace=world.space, role=role, created_by=world.actor, token_digest=uuid4().hex + uuid4().hex[:32],
                expires_at=world.term.ends_at)


def revoke(invoke, case, patch):
    end = case.bounds[1]
    for at in (end - EDGE, end):
        world = mk_world(case)
        invitation = _invitation(world, world.member)
        freeze(patch, at)
        before = world.member.credential_generation
        invoke(world.member, reason="census", actor=world.member, all_credentials=False)
        invitation.refresh_from_db()
        assert invitation.revoked_at == at, (case.name, at)  # one clock for every row the revocation stamps
        assert world.member.credential_generation == before + 1, case.name


def revoke_sessions(invoke, case, patch):
    end = case.bounds[1]
    for at in (end - EDGE, end):
        world = mk_world(case)
        invitation = _invitation(world, world.member)
        freeze(patch, at)
        before = world.member.credential_generation
        counts = invoke(world.member)
        invitation.refresh_from_db()
        assert invitation.revoked_at is None and "staff_invitations" not in counts, (case.name, at)  # sessions only
        assert world.member.credential_generation == before + 1, case.name


def revoke_loser(invoke, case, patch):
    from apps.accounts.models_staff_invitations import StaffInvitation
    end = case.bounds[1]
    for at in (end - EDGE, end):
        world = mk_world(case)
        fresh = _invitation(world, world.member)
        kept = _invitation(world, world.member)
        stamp(kept, revoked_at=case.bounds[0])
        assert invoke(StaffInvitation, fresh, now=at) is True and invoke(StaffInvitation, StaffInvitation.objects.get(pk=kept.pk), now=at) is True
        assert StaffInvitation.objects.get(pk=fresh.pk).revoked_at == at, (case.name, at)
        assert StaffInvitation.objects.get(pk=kept.pk).revoked_at == case.bounds[0], (case.name, at)  # an earlier revocation is kept


def deletion(invoke, case, patch):
    from apps.accounts.models_reauthentication import ReauthenticationSession
    from apps.accounts.reauthentication import WINDOW, RecentAuthenticationRequired
    end = case.bounds[1]
    for stored, at, accepted in ((end - WINDOW, end, True), (end - WINDOW, end + EDGE, False), (end, end - EDGE, False), (end, end, True)):
        request, user, _ = reauth_world(patch)
        session = ReauthenticationSession.objects.get(session_id=request.auth["sid"])
        stamp(session, auth_time=stored)
        freeze(patch, at)
        if accepted:
            result = invoke(request)
            assert result["purge_after"] == at + timedelta(days=settings.ACCOUNT_DELETION_RETENTION_DAYS), (case.name, stored, at)  # elapsed days, never local days
        else:
            with pytest.raises(RecentAuthenticationRequired):
                invoke(request)


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("accounts.credential_revocation", "_revoke", revoke),
    _case("accounts.credential_revocation", "revoke_account_sessions", revoke_sessions),
    _case("accounts.account_merge_walk", "revoke_loser", revoke_loser),
    _case("accounts.account_deletion", "_attempt", deletion),
))
DATABASE_CASES = set(CASES)
