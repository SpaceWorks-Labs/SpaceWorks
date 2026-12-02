"""GrantRequest -> GrantAward -> ReimbursementClaim built through the real workflows, in that order.

``event_reimbursements_grantaward_rg_guard`` refuses an award whose pool is not the one bound to the
request's programme/kind, and a claim FK needs that award, so neither can be sampled (decision 576).
Mirrors tests/event_reimbursements/helpers.py ``requested`` / ``accepted``; the claim row is created as
``submitted`` there does (a plain insert bound to the accepted award).
"""
from types import SimpleNamespace
from uuid import uuid4

LABELS = frozenset({
    "event_reimbursements.GrantRequest", "event_reimbursements.GrantAward",
    "event_reimbursements.ReimbursementClaim",
})


def grant_rows(world, rows, as_member=False, owner_name="d07-grant-owner", stage="claim"):
    """``rows`` is the programme/pool dict from ``reimbursement_rows``; the chain is cached in it.

    ``as_member``: member routes act as the world actor, so the actor owns the request and a separate
    finance staff member decides it (an owner cannot review their own request).
    """
    if "event_reimbursements.GrantAward" in world.objects or (stage == "requested" and "grant_request" in world.objects):
        return world.objects
    from apps.accounts import reauthentication
    from apps.event_reimbursements import award_workflow, request_workflow
    from apps.event_reimbursements.models import GrantAward, GrantRequest, ReimbursementClaim
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.accounts.test_reauthentication import request as session_request
    from tests.event_reimbursements.conftest import cmd
    from tests.event_reimbursements.helpers import block
    from tests.accounts.account_factories import make_staff
    from tests.events.checkin_helpers import make_member, register

    event, programme, pool = rows["event"], rows["programme"], rows["pool"]
    owner = world.actor if as_member else make_member(world.space, username=owner_name)
    if not event.registrations.filter(member=owner).exists():
        register(event, owner)
    reviewer = make_staff(world.space, username="d07-grant-finance") if as_member else world.actor
    finance = session_request(reviewer)
    reauthentication.stamp(finance)
    member_session = session_request(owner, surface="member")
    amount = 10000
    with boundary_tenant_write(world.space.pk):
        request_workflow.submit(event_id=event.pk, actor=owner, request=member_session, data=cmd(
            reimbursement_request=block(SimpleNamespace(programme=programme, event=event), amount)))
        grant = GrantRequest.objects.get(event=event, member=owner)
        pool.refresh_from_db()
        if stage == "requested":  # a request nobody has decided yet: the only state a requester can still withdraw
            world.objects.update({"event_reimbursements.GrantRequest": grant, "grant_request": grant,
                                  "event_reimbursements.ReimbursementBudgetPool": pool, "pool": pool})
            return world.objects
        award_workflow.decide(request=finance, event_id=event.pk, request_id=grant.pk, data=cmd(
            grant.version, expected_award_version=None, expected_pool_version=pool.version, outcome="award",
            amount_minor=amount, currency="INR", reason_code="need_based"))
        award = GrantAward.objects.get(request=grant)
        if stage == "offered":  # awarded but not yet answered: what accept/decline act on
            grant.refresh_from_db()
            pool.refresh_from_db()
            world.objects.update({
                "event_reimbursements.GrantRequest": grant, "grant_request": grant,
                "event_reimbursements.GrantAward": award, "award": award,
                "event_reimbursements.ReimbursementBudgetPool": pool, "pool": pool})
            return world.objects
        award_workflow.respond(event_id=event.pk, actor=owner, request=member_session,
            data=cmd(award.version, award_revision=award.revisions.get().revision), accept=True)
        award.refresh_from_db()
        grant.refresh_from_db()
        claim = ReimbursementClaim.objects.create(award=award, event=event, member=owner,
            effective_due_at=programme.claim_due_at)
    pool.refresh_from_db()
    world.objects.update({
        "event_reimbursements.GrantRequest": grant, "grant_request": grant,
        "event_reimbursements.GrantAward": award, "award": award,
        "event_reimbursements.ReimbursementClaim": claim, "claim": claim,
        "event_reimbursements.ReimbursementBudgetPool": pool, "pool": pool})
    return world.objects


def grant_rows_for(operation, world):
    """Seed the request/award/claim chain for a reimbursement or payout route (called by D02's for_operation)."""
    from tests.census.adapters.d07_reimbursement_rows import reimbursement_rows
    rows = reimbursement_rows(world)
    return grant_rows(world, rows, as_member=str(getattr(operation, "name", "")).startswith("member-"))
