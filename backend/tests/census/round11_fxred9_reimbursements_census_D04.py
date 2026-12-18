"""Reimbursement pause duration and budget release timestamps."""
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import Mock
from uuid import uuid4

from django.db import transaction

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def setup(case, patch):
    from django.conf import settings

    from apps.event_reimbursements.models import GrantAward, GrantRequest, ReimbursementBudgetPool, ReimbursementProgramme
    from apps.events.models import Event
    from tests.accounts.test_reauthentication import PASSWORD
    from tests.events.ticketing_helpers import account

    patch.setattr(settings, "PII_ENCRYPTION_ENABLED", False)
    world, end = seed_world(case.now), case.bounds[1]
    world.actor.set_password(PASSWORD)
    world.actor.save(update_fields=["password"])
    event = Event.objects.create(makerspace=world.space, title="Workshop", status="published", starts_at=end + timedelta(days=1),
                                 ends_at=end + timedelta(days=2), registration_audience="accounts")
    programme = ReimbursementProgramme.objects.create(event=event, currency="INR", claim_due_at=end + timedelta(days=10),
        enabled=True, approved_by=world.actor, initialization_operation_id=uuid4(), initialization_digest="a" * 64)
    pool = ReimbursementBudgetPool.objects.create(programme=programme, currency="INR", total_minor=100)
    member = account(f"d04-reimb-{world.space.slug}")
    grant = GrantRequest.objects.create(programme=programme, event=event, member=member,
                                        request_phase="application", mode="rail", currency="INR")
    award = GrantAward.objects.create(request=grant, pool=pool, amount_minor=60, currency="INR", rule_revision=1,
                                      offered_at=end - timedelta(days=1), accept_by=end, issued_by=world.actor)
    return NS(world=world, event=event, programme=programme, pool=pool, member=member, award=award, end=end)


def release(invoke, case, patch):
    from apps.event_reimbursements.budget_service import reserve_locked
    from apps.event_reimbursements.models import BudgetEntry

    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        ctx = setup(case, patch)
        actor = ctx.world.actor
        operation = uuid4()
        freeze(patch, at)
        with transaction.atomic():
            reservation = reserve_locked(ctx.pool, ctx.award, 60, operation_id=uuid4(), actor=actor, reason_code="award")
            for _ in range(2):
                assert invoke(ctx.pool, reservation, operation_id=operation, actor=actor, reason_code="declined") is None
        ctx.pool.refresh_from_db()
        reservation.refresh_from_db()
        assert (reservation.released_at, reservation.state, reservation.held_minor, ctx.pool.reserved_minor) == (at, "released", 0, 0)
        assert BudgetEntry.objects.filter(pool=ctx.pool, operation_id=operation, kind="release").count() == 1


def paused_claim(ctx, start):
    from apps.event_reimbursements.models import ReimbursementClaim

    ctx.programme.clock_paused_at = start
    ctx.programme.save(update_fields=["clock_paused_at"])
    due = ctx.end + timedelta(days=10)
    return ReimbursementClaim.objects.create(award=ctx.award, event=ctx.event, member=ctx.member, state="returned_for_info",
                                             effective_due_at=due, info_due_at=due + timedelta(days=1),
                                             appeal_due_at=due + timedelta(days=2))


def assert_resumed(ctx, claim, elapsed):
    from apps.event_reimbursements.models import ReimbursementWorkItem

    ctx.programme.refresh_from_db()
    claim.refresh_from_db()
    assert ctx.programme.clock_paused_at is None
    assert claim.due_revision == 2
    due = ctx.end + timedelta(days=10) + elapsed
    assert (claim.effective_due_at, claim.info_due_at, claim.appeal_due_at) == (due, due + timedelta(days=1), due + timedelta(days=2))
    work = ReimbursementWorkItem.objects.get(claim=claim, kind="claim_expiry")
    assert (work.state, work.due_at) == ("pending", claim.info_due_at)


def resume(invoke, case, patch):
    end = case.bounds[1]
    start = end - timedelta(hours=1)
    for at in (end - EDGE, end, end + EDGE):
        ctx = setup(case, patch)
        claim = paused_claim(ctx, start)
        with transaction.atomic():
            invoke(ctx.programme, space=ctx.world.space, actor=ctx.world.actor, now=at)
        assert_resumed(ctx, claim, at - start)


def configure(invoke, case, patch):
    from apps.accounts import reauthentication
    from tests.event_reimbursements.conftest import PASSWORD, cmd, keyless_setup, session_request

    ctx = setup(case, patch)
    end = ctx.end
    freeze(patch, end - EDGE)
    request = session_request(ctx.world.actor)
    reauthentication.verify(request, password=PASSWORD)

    def toggle(enabled):
        values = cmd(ctx.programme.version, settings={"enabled": enabled}, policy_revision=ctx.programme.finance_policy_revision,
                     pool_id=ctx.pool.pk, expected_pool_version=ctx.pool.version, budget_delta_minor=0, reason_code="approved")
        with keyless_setup():
            invoke(request=request, event_id=ctx.event.pk, data=values)
        ctx.pool.refresh_from_db()
        ctx.programme.refresh_from_db()
        assert ctx.programme.enabled is enabled

    toggle(False)
    assert ctx.programme.clock_paused_at == end - EDGE
    claim = paused_claim(ctx, end - EDGE)
    freeze(patch, end + EDGE)
    toggle(True)
    assert_resumed(ctx, claim, 2 * EDGE)


def module_clock(invoke, case, patch):
    ctx = setup(case, patch)
    end = ctx.end
    actor = ctx.world.actor
    freeze(patch, end - EDGE)
    with transaction.atomic():
        assert invoke(ctx.world.space, enabled=False, actor=actor) is None
    ctx.programme.refresh_from_db()
    assert ctx.programme.clock_paused_at == end - EDGE
    claim = paused_claim(ctx, end - EDGE)
    freeze(patch, end + EDGE)
    with transaction.atomic():
        assert invoke(ctx.world.space, enabled=True, actor=actor) is None
    assert_resumed(ctx, claim, 2 * EDGE)


def expire_appeal(invoke, case, patch):
    from apps.encryption.events_admission import grant_scope, strict_scope
    from apps.event_reimbursements.budget_service import reserve_locked
    from apps.event_reimbursements.models import ClaimAppeal, ClaimDecision, ClaimRevision, GrantRequest
    from apps.events.runtime_admission import declare_private_scope
    from apps.events.services_capabilities import admit_capabilities
    from apps.makerspaces.guards import require_module
    from apps.payments.event_payouts.errors import require

    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        ctx = setup(case, patch)
        actor = ctx.world.actor
        claim = paused_claim(ctx, end - timedelta(days=1))
        submitted_at = end - timedelta(hours=1)
        revision = ClaimRevision.objects.create(claim=claim, submitted_by=ctx.member, submitted_at=submitted_at,
                                                revision=1, currency="INR", total_minor=60)
        prior = ClaimDecision.objects.create(claim=claim, revision=revision, sequence=1, actor=actor, outcome="rejected",
                                             approved_total_minor=0, award_minor=60, currency="INR", attendance_revision=0,
                                             decided_at=submitted_at, reason_code="receipts_missing")
        appeal = ClaimAppeal.objects.create(claim=claim, submitted_by=ctx.member, submitted_at=submitted_at + EDGE,
                                            statement="Please review", original_decision=prior)
        command = NS(actor=actor, event=ctx.event, data={"operation_id": uuid4()}, audit=Mock())

        def revalidate(event):
            require_module(event.makerspace, "event_reimbursements")
            require(GrantRequest.objects.filter(pk=ctx.award.request_id, event=event,
                member=ctx.member, programme__enabled=True, programme__imported_paused=False,
                programme__approved_by=actor).exists(), "not_found", status=404)

        freeze(patch, at)
        with transaction.atomic(), strict_scope(ctx.event.pk, fresh=True), grant_scope():
            admit_capabilities(ctx.event, "staged_forms.transactions.command", revalidate=revalidate,
                               context={"owner_member_id": ctx.member.pk})
            declare_private_scope((ctx.event.pk,), (ctx.event.makerspace_id,), (ctx.member.pk, actor.pk))
            reservation = reserve_locked(ctx.pool, ctx.award, 60, operation_id=uuid4(), actor=actor, reason_code="award")
            values = dict(pool=ctx.pool, award=ctx.award, claim=claim, obligation=None,
                          reservation=reservation, reason="claim_deadline")
            assert invoke(command, **values) is True
            assert invoke(command, **values) is False
        appeal.refresh_from_db()
        claim.refresh_from_db()
        reservation.refresh_from_db()
        assert (appeal.resolution_at, appeal.resolved_decision_id) == (at, prior.pk)
        assert (claim.state, claim.domain_closed_at, reservation.state) == ("rejected", at, "released")


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("event_reimbursements.budget_service", "release_locked", release),
        ("event_reimbursements.programme_workflow", "_resume_claim_clock", resume),
        ("event_reimbursements.programme_workflow", "configure", configure),
        ("event_reimbursements.programme_workflow", "module_clock_changed", module_clock),
        ("event_reimbursements.deadlines", "_expire_appeal_locked", expire_appeal),
    )
}
DATABASE_CASES = set(CASES)
