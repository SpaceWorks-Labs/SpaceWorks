"""Round 27 shard 03 (decisions 627, 760, 996): the remaining reimbursement claim commands through the real attended-claim journey
(``round11_r26b_03_census_D04.claim_world``).

* ``claim_commands.attest``                  a finance attendance attestation needs ``event.starts_at <= attended_at <= event.ends_at`` (both ends INCLUSIVE):
                                             ``starts_at - 1us`` and ``ends_at + 1us`` are ``invalid_attendance_attestation``
* ``claim_finality.finalize_terminal_locked`` a rejected claim finalizes (``domain_closed_at = now``) once ``now >= appeal_due_at``; before it, the call is a no-op
* ``claim_commands.withdraw``                the owner's withdrawal closes the award and finalizes the claim, both stamped with the call instant (``now``)
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r24b_world_census_D04 import edges, freeze
from tests.census.round11_r26b_03_census_D04 import claim_world
from tests.census.round11_r26b_world_census_D04 import DAY, EDGE, HOUR, key
from tests.census.round11_r26b_world_reimb_census_D04 import fresh, refused


def attest(invoke, case, patch):
    from tests.event_reimbursements.conftest import cmd
    end, _ = edges(case)
    for offset, pick, live in ((-EDGE, "starts_at", False), (0 * EDGE, "starts_at", True), (0 * EDGE, "ends_at", True), (EDGE, "ends_at", False)):
        world, claim, _line = claim_world(patch, end, due=end + DAY, submitted=True)
        registration = claim.award.request.registration
        registration.refresh_from_db()
        at = getattr(world.event, pick) + offset
        fresh(world)
        data = cmd(claim.version, registration_id=registration.pk, expected_attendance_revision=registration.attendance_revision,
                   attended_at=at, venue_evidence_refs=["staff:venue-desk"], reason_code="attendance_exception", note="")
        code = refused(lambda: invoke(request=world.finance, event_id=world.event.pk, claim_id=claim.pk, data=data))
        assert (code is None) is live and (live or code == "invalid_attendance_attestation"), (case.name, pick, offset, code)


def finalize(invoke, case, patch):
    from apps.event_reimbursements import claim_finality, claim_workflow
    from apps.event_reimbursements.models import ReimbursementClaim
    from tests.event_reimbursements.conftest import cmd
    from tests.event_reimbursements.helpers import decision_data
    end, probes = edges(case)
    for at, closed in zip(probes, (False, True, True), strict=True):
        world, claim, line = claim_world(patch, end, due=end + DAY, submitted=True)
        data = decision_data(world, claim, line["line_uuid"], 0, outcome="rejected")
        claim_workflow.decide(request=world.finance, event_id=world.event.pk, claim_id=claim.pk, data=data)
        ReimbursementClaim.objects.filter(pk=claim.pk).update(appeal_due_at=end)
        claim.refresh_from_db()
        freeze(patch, at)
        fresh(world)
        patch.setattr(claim_finality, "finalize_terminal_locked", lambda ctx, row, **kw: invoke(ctx, row, **kw))
        claim_finality.finalize_terminal(request=world.finance, event_id=world.event.pk, claim_id=claim.pk, data=cmd(claim.version))
        claim.refresh_from_db()
        assert (claim.domain_closed_at is not None) is closed, (case.name, at, claim.domain_closed_at)
        assert not closed or claim.domain_closed_at == at, (case.name, at, claim.domain_closed_at)


def withdraw(invoke, case, patch):
    from tests.event_reimbursements.conftest import cmd
    end, probes = edges(case)
    for at in probes:
        world, claim, _line = claim_world(patch, end, due=end + DAY, drafted=True)
        freeze(patch, at)
        fresh(world)
        invoke(event_id=world.event.pk, actor=world.owner, request=world.member_session, data=cmd(claim.version))
        claim.refresh_from_db()
        claim.award.refresh_from_db()
        assert claim.state == "withdrawn" and claim.award.closed_at == at and claim.domain_closed_at == at, (case.name, at, claim.award.closed_at)


_C, _F = "event_reimbursements.claim_commands", "event_reimbursements.claim_finality"
CASES = {
    key(_C, "attest"): callable_case(key(_C, "attest"), attest),
    key(_F, "finalize_terminal_locked"): callable_case(key(_F, "finalize_terminal_locked"), finalize),
    key(_C, "withdraw"): callable_case(key(_C, "withdraw"), withdraw),
}
DATABASE_CASES = set()
TRANSACTIONAL_CASES = set(CASES)
