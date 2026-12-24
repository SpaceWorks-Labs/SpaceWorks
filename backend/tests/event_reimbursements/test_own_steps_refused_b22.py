"""backend-B22-r2 F4 F5: each staff step refuses the person whose money it is (PostgreSQL)."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.accounts import reauthentication
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.event_reimbursements import award_workflow, claim_workflow, direct_booking
from apps.event_reimbursements.projections import claim_detail
from apps.events.models import EventCommandReceipt
from apps.payments.event_payouts import (authority, eligibility_workflow, exports, obligation_workflow, payee_workflow,
                                         payout_workflow)
from apps.payments.event_payouts.command_models import EventPayoutCommandReceipt
from apps.payments.event_payouts.errors import PayoutError
from apps.payments.event_payouts.obligation_models import EventPayoutObligation
from tests.accounts.account_factories import grant_staff_role
from tests.accounts.test_reauthentication import PASSWORD, request as session_request

from .conftest import cmd, keyed
from .helpers import decision_data, submitted
from .own_steps import BATCH_STEPS, STAFF_STEPS

pytestmark = pytest.mark.django_db(transaction=True)
F, C = "finance-event-", "admin-event-reimbursement-"


def _payout(call, **fixed):
    return lambda s, data: call(request=keyed(s.session, data), obligation_id=s.obligation.pk, data=data, **fixed)


def _claim(call, **fixed):
    return lambda s, data: call(request=s.session, event_id=s.event.pk, claim_id=s.claim.pk, data=data, **fixed)


def _request(call):
    return lambda s, data: call(request=s.session, event_id=s.event.pk, request_id=s.claim.award.request_id, data=data)


# The refusal comes before a step reads its own fields, so only the fields needed to reach it are given.
STEPS = {
    C + "request-decide": (_request(award_workflow.decide), {}),
    C + "direct-booking": (_request(direct_booking.record), {"amount_minor": 100}),
    C + "direct-booking-cancel": (_request(direct_booking.cancel), {}),
    C + "claim-review": (lambda s, data: claim_workflow.recommend(
        event_id=s.event.pk, actor=s.session.user, request=s.session, claim_id=s.claim.pk, data=data), {}),
    C + "claim-correct-decision": (_claim(claim_workflow.decide, correction=True), {}),
    C + "claim-extend": (_claim(claim_workflow.extend), {}),
    C + "attendance-attest": (_claim(claim_workflow.attest), {}),
    C + "receipt-override": (_claim(claim_workflow.receipt_override), {"allocations": [], "asset_id": 0}),
    F + "payout-record": (_payout(payout_workflow.record), {}),
    F + "payout-amend": (_payout(payout_workflow.amend, entry_id=uuid4()), {}),
    F + "payout-cancel": (_payout(obligation_workflow.cancel_unpaid), {
        "expected_revision_sequence": 1, "expected_pool_version": 1, "reason_code": "other", "note": "mine"}),
    F + "payee-verify": (_payout(payee_workflow.review, verified=True), {}),
    F + "payee-request-correction": (_payout(payee_workflow.review, verified=False), {}),
    F + "payee-reveal": (_payout(payee_workflow.reveal), {"purpose": "verify_routing"}),
    F + "payout-hold": (_payout(eligibility_workflow.hold), {}),
    F + "payout-release-hold": (_payout(eligibility_workflow.hold, release=True), {}),
    F + "payout-acknowledge-eligibility": (_payout(eligibility_workflow.acknowledge), {}),
    F + "payout-export": (lambda s, data: exports.create(
        request=keyed(s.session, data), makerspace_id=s.space.pk, data=data), None),
}


def test_every_listed_step_is_tried():
    assert set(STEPS) == {*STAFF_STEPS, *BATCH_STEPS}


@pytest.fixture
def approved(world, monkeypatch):
    """The member's claim is approved by a colleague; the member then gets a finance role too."""
    world.claim, _asset, line_id = submitted(world, monkeypatch)
    claim_workflow.decide(request=world.finance, event_id=world.event.pk, claim_id=world.claim.pk,
                          data=decision_data(world, world.claim, line_id, 10000))
    world.claim.refresh_from_db()
    world.obligation = EventPayoutObligation.objects.get(source_uuid=world.claim.uuid)
    grant_staff_role(world.owner, world.space)
    world.owner = User.objects.get(pk=world.owner.pk)
    return world


def _session(user):
    session = session_request(user)
    reauthentication.verify(session, password=PASSWORD)
    return session


def _refused(state, step):
    call, extra = STEPS[step]
    data = cmd(0, obligation_ids=[state.obligation.pk]) if extra is None else cmd(state.obligation.version, **extra)
    before = (AuditLog.objects.count(), EventCommandReceipt.objects.count(), EventPayoutCommandReceipt.objects.count())
    with pytest.raises(PayoutError) as refused:
        call(state, data)
    assert (refused.value.detail["code"], refused.value.status_code) == ("self_decision", 403)
    versions = state.claim.version, state.obligation.version
    state.claim.refresh_from_db(); state.obligation.refresh_from_db()
    assert (state.claim.version, state.obligation.version) == versions
    assert before == (AuditLog.objects.count(), EventCommandReceipt.objects.count(),
                      EventPayoutCommandReceipt.objects.count())


@pytest.mark.parametrize("step", sorted(STEPS))
def test_the_person_whose_money_it_is_cannot_take_the_step(approved, step):
    approved.session = _session(approved.owner)
    _refused(approved, step)


@pytest.mark.parametrize("step", [F + "payout-record", C + "claim-extend"])
def test_a_claim_of_an_account_merged_into_the_actor_is_their_own(approved, monkeypatch, step):
    approved.session = _session(approved.manager)
    monkeypatch.setattr(authority, "actor_ids_for", lambda _actor: {approved.manager.pk, approved.owner.pk})
    _refused(approved, step)


def test_a_colleague_still_takes_the_step_and_only_the_colleague_is_offered_it(approved):
    from apps.payments.event_payouts.queries import allowed_actions
    colleague, own = _session(approved.manager), _session(approved.owner)
    assert allowed_actions(approved.obligation, request=own) == ["read"]
    assert "acknowledge_eligibility" in allowed_actions(approved.obligation, request=colleague)
    assert claim_detail(approved.claim, finance=True)["allowed_actions"] == ["correct_decision"]
    assert claim_detail(approved.claim, finance=True, own_ids={approved.owner.pk})["allowed_actions"] == []
    data = cmd(approved.obligation.version, eligibility_revision=approved.obligation.eligibility_revision,
               kind="retention", reason_code="finance_review", hold_until=timezone.now() + timedelta(days=3))
    held = eligibility_workflow.hold(request=keyed(colleague, data), obligation_id=approved.obligation.pk, data=data)
    assert held["hold_id"]
