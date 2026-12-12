"""Round 26B shard 02 (decisions 627, 760, 996): reimbursement AWARD deadlines through the real journey (``round11_r26b_world_reimb_census_D04``).

The deadline is an absolute instant (``accept_by``), never a tenant day; the offer is made and answered by the real commands against a persisted programme,
request, pool and reservation, with the clock frozen around the New York scenario day's end:

* ``award_workflow.decide``   an offer made at ``now`` expires at ``min(now + award_accept_days elapsed days, event.ends_at - 1us)`` and is stamped ``offered_at = now``
                              (checked for both arms: a 4-day window inside a 10-day event, and a 1-day event that ends first)
* ``award_workflow.respond``  an owner may accept only while ``now < accept_by`` (strict): at ``end - 1us`` the offer is accepted, at ``end`` and ``end + 1us`` it is closed
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r26b_world_census_D04 import DAY, EDGE, key
from tests.census.round11_r26b_world_reimb_census_D04 import fresh, refused, reimb_world
from tests.census.round11_r24b_world_census_D04 import edges, freeze


def offer(world, at, **overrides):
    """Request + finance offer at ``at``; returns the persisted award."""
    from apps.event_reimbursements.award_models import GrantAward
    from tests.event_reimbursements.conftest import cmd
    from tests.event_reimbursements.helpers import requested
    grant = requested(world)
    world.pool.refresh_from_db()
    fresh(world)
    from apps.event_reimbursements import award_workflow
    award_workflow.decide(request=world.finance, event_id=world.event.pk, request_id=grant.pk,
        data=cmd(grant.version, expected_award_version=None, expected_pool_version=world.pool.version,
                 outcome="award", amount_minor=10000, currency="INR", reason_code="need_based", **overrides))
    return GrantAward.objects.get(request=grant)


def decide(invoke, case, patch):
    end, probes = edges(case)
    from apps.event_reimbursements.award_models import GrantAward
    from tests.event_reimbursements.conftest import cmd
    from tests.event_reimbursements.helpers import requested
    for event_days, window in ((10, 4 * DAY), (1, None)):
        for at in probes:
            world = reimb_world(patch, at, event_days=event_days)
            grant = requested(world)
            world.pool.refresh_from_db()
            fresh(world)
            invoke(request=world.finance, event_id=world.event.pk, request_id=grant.pk,
                   data=cmd(grant.version, expected_award_version=None, expected_pool_version=world.pool.version,
                            outcome="award", amount_minor=10000, currency="INR", reason_code="need_based"))
            award = GrantAward.objects.get(request=grant)
            expected = at + window if window else world.event.ends_at - EDGE
            assert (award.offered_at, award.accept_by) == (at, expected), (case.name, event_days, at, award.offered_at, award.accept_by)


def respond(invoke, case, patch):
    from apps.event_reimbursements.award_models import GrantAward
    end, probes = edges(case)
    for at, live in zip(probes, (True, False, False), strict=True):
        world = reimb_world(patch, at)
        award = offer(world, at)
        GrantAward.objects.filter(pk=award.pk).update(accept_by=end)
        award.refresh_from_db()
        freeze(patch, at)
        fresh(world)
        from tests.event_reimbursements.conftest import cmd
        code = refused(lambda: invoke(event_id=world.event.pk, actor=world.owner, request=world.member_session,
                                      data=cmd(award.version, award_revision=award.revisions.get().revision), accept=True))
        award.refresh_from_db()
        assert (code is None) is live and (award.state == "accepted") is live, (case.name, at, code, award.state)
        assert live or code == "award_offer_closed", (case.name, at, code)


_A = "event_reimbursements.award_workflow"
CASES = {
    key(_A, "decide"): callable_case(key(_A, "decide"), decide),
    key(_A, "respond"): callable_case(key(_A, "respond"), respond),
}
DATABASE_CASES = set()
TRANSACTIONAL_CASES = set(CASES)
