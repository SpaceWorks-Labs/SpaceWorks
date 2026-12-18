"""Round 11 round-11 shard 12 (decision 832): the staff MFA grace close and the membership-request vouches.

Stored-instant ``liveness`` rows (``round11_r5_world``: a fresh persisted tenant per check, the New York scenario day's END probed at
``end - 1us`` / ``end`` / ``end + 1us``):

* ``mfa_grace.close_grace``  closing an open grace moves ``ends_at`` to the closing instant only while ``ends_at > now`` (strict: a grace that
  ends exactly now is left as it is)
* ``membership_vouching.valid_vouches``  a vouch counts while ``expires_at > now`` (strict) and only when the voucher has been active for
  ``voucher_min_tenure_days`` of ELAPSED time (``activated_at <= now - N days``, inclusive)
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.round11_r8_world_census_D04 import ZERO, effect, new_user
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
TENURE = 7
POLICY = NS(voucher_min_tenure_days=TENURE)


def _grace(tenant, value):
    from apps.accounts.models_mfa_grace import StaffMfaGrace
    return fill(StaffMfaGrace, tenant.ctx, user=new_user("gr"), started_at=value - HOUR, ends_at=value)


def _close(invoke, tenant, at, row):
    invoke(row.user, now=at)


def _vouch(tenant, expires_at, activated_at):
    from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
    from apps.makerspaces.models_admission import MembershipVouch
    from tests.fixed_roles.helpers import assign_builtin_roles
    voucher = new_user("vo")
    membership = assign_builtin_roles(voucher, tenant.space, "member")
    MakerspaceMembership.objects.filter(pk=membership.pk).update(activated_at=activated_at)
    request = fill(MembershipRequest, tenant.ctx, makerspace=tenant.space, user=new_user("rq"))
    return fill(MembershipVouch, tenant.ctx, makerspace=tenant.space, request=request, voucher=voucher, expires_at=expires_at)


def _expiring(tenant, value):
    return _vouch(tenant, value, value - 365 * DAY)


def _tenured(tenant, value):
    return _vouch(tenant, value + 365 * DAY, value)


def _counted(invoke, tenant, at, row):
    return [row.pk] if invoke(row.request, POLICY, now=at).filter(pk=row.pk).exists() else []


_G, _V = "accounts.mfa_grace", "makerspaces.membership_vouching"
CASES = {
    key(_G, "close_grace"): liveness(key(_G, "close_grace"), ((_grace, "live_gt", ZERO),),
                                     effect(_close, lambda row: row.ends_at != row.started_at + HOUR), scoped=False, per_probe=True),
    key(_V, "valid_vouches"): liveness(key(_V, "valid_vouches"),
                                       ((_expiring, "live_gt", ZERO), (_tenured, "due_lte", timedelta(days=TENURE))), _counted,
                                       scoped=False),
}
DATABASE_CASES = set(CASES)
