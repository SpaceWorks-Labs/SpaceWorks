"""Round 32 lane B shard 14 (decisions 627, 760, 223, 1016): guardian consent of a minor is live while ``valid_until > now`` (strict).

World: ``mk_world`` (New York space, member = the minor) with ``membership.minors`` on, published guardian terms, a declared-under-age ``MinorProfile`` and one ``GuardianConsent`` ending at the scenario's local midnight.

* ``minors_guard.evaluate``  at ``valid_until - 1us`` the consent is current (no consent refusal); at ``valid_until`` the first refusal is ``guardian_consent_expired``.
* ``views_community_minor_status.own_status``  state ``current`` (with the ``valid_until`` echoed) one microsecond before, ``expired`` at the instant.
"""
from datetime import timedelta

from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.scenarios_census_D04 import EDGE, key

CONSENT_CODES = {"guardian_consent_expired", "guardian_consent_required", "guardian_terms_missing"}


def minors(case):
    from apps.makerspaces.community_policy import policy_for
    from apps.makerspaces.models import GuardianConsent, GuardianConsentTerms, MinorProfile
    from tests.makerspaces.l4_helpers import features_on
    world = mk_world(case)
    features_on(world.space, "minors")
    world.space.refresh_from_db()
    policy = policy_for(world.space)
    policy.minors_admitted, policy.minors_minimum_age = True, 0
    policy.save()
    terms = GuardianConsentTerms.objects.create(makerspace=world.space, body="Terms", version="v1")
    profile = MinorProfile.objects.create(makerspace=world.space, user=world.member, declared_under_age=True, guardian_name="Guardian")
    end = case.bounds[1]
    GuardianConsent.objects.create(makerspace=world.space, profile=profile, terms=terms, terms_version=terms.version, method="staff_recorded",
                                   signed_name="Guardian", signed_at=end - timedelta(days=2), valid_until=end)
    return world, end


def evaluate(case, patch):
    from apps.makerspaces.minors_guard import evaluate as run
    world, end = minors(case)
    before = run(world.member, world.space, "borrow", now=end - EDGE)
    assert before is None or before[0] not in CONSENT_CODES, (case.name, before)
    after = run(world.member, world.space, "borrow", now=end)
    assert after is not None and after[0] == "guardian_consent_expired", (case.name, after)


def own_status(case, patch):
    from apps.makerspaces.views_community_minor_status import own_status as run
    world, end = minors(case)
    live = run(world.member, world.space, now=end - EDGE)
    assert (live["applies"], live["state"], live["valid_until"]) == (True, "current", end), (case.name, live)
    gone = run(world.member, world.space, now=end)
    assert (gone["applies"], gone["state"], gone["valid_until"]) == (True, "expired", None), (case.name, gone)


CASES = {
    key("makerspaces.minors_guard", "evaluate"): evaluate,
    key("makerspaces.views_community_minor_status", "own_status"): own_status,
}
DATABASE_CASES = set(CASES)
