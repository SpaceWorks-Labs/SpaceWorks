"""Round 12 shard 08 (decisions 832, 898): guardian consent for minors - one MinorProfile world.

* ``minors.current_consent``  a consent counts while ``valid_until > now`` (strict: dead AT the instant), for the CURRENT active terms
* ``minors.sign_consent``  a new consent is valid for ``consent_valid_days`` of ELAPSED time from the signing instant (``valid_until = now + N * 24 h``, never "until a local date"),
  asserted at all five scenarios; the signing instant itself is stored as given
"""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import liveness, tenants
from tests.census.round11_r8_world_census_D04 import ZERO, new_user
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)


def _profile_world(tenant):
    from apps.makerspaces.models_minors import GuardianConsentTerms, MinorProfile
    profile = fill(MinorProfile, tenant.ctx, makerspace=tenant.space, user=new_user("mn"), guardian_user=tenant.member)
    terms = fill(GuardianConsentTerms, tenant.ctx, makerspace=tenant.space, version="v1", body="terms", is_active=True)
    return profile, terms


def _consent(tenant, value):
    from apps.makerspaces.models_minors import GuardianConsent
    profile, terms = _profile_world(tenant)
    return fill(GuardianConsent, tenant.ctx, profile=profile, makerspace=tenant.space, terms=terms, terms_version="v1",
                method="staff_recorded", signed_name="Guardian", signed_at=value - DAY, valid_until=value)


def _current(invoke, tenant, at, row):
    return invoke(row.profile, at)


def sign(invoke, case, patch):
    from apps.makerspaces.minors import policy_for
    end = case.bounds[1]
    own = tenants(mk_world(case))[0]
    profile, _terms = _profile_world(own)
    consent = invoke(own.actor, profile, "Guardian Name", accepted=True, method="staff_recorded", now=end)
    assert consent.signed_at == end, case.name
    assert consent.valid_until == end + timedelta(days=policy_for(own.space).consent_valid_days), case.name


_M = "makerspaces.minors"
CASES = {
    key(_M, "current_consent"): liveness(key(_M, "current_consent"), ((_consent, "live_gt", ZERO),), _current),
    key(_M, "sign_consent"): callable_case(key(_M, "sign_consent"), sign),
}
DATABASE_CASES = set(CASES)
