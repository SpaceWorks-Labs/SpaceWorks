"""D15 notice proofs, ledger side: claims, maker-checker proposals, held captures, disputes.

One test per catalogue event key. Each drives the real producer seam, then asserts the exact
envelope rows (recipient, audience, source) and that a refused or replayed transition adds none.
"""

from datetime import date, timedelta

import pytest

from apps.payments.maker_checker import ConfirmationConflict
from apps.payments.models import Payment, PaymentCaptureFlag, PaymentDispute, SettlementConfirmation
from apps.payments.offline_claims import ClaimConflict, confirm_claim, reject_claim, submit_claim
from apps.payments.reconciliation import mark_offline
from apps.payments.services_webhooks import apply_webhook_event
from tests.l5_local.helpers import dues, setup
from tests.payments.notice_proofs_d15_pay_helpers import (  # noqa: F401
    LEDGER_SOURCE, envelopes, inline_notices, member_rows, second_staff, staff_rows,
)
from tests.return_helpers import settlement_details

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def yesterday():
    return date.today() - timedelta(days=1)


def pending_claim(slug, commit, *features):
    space, manager, payer = setup(slug, "billing.offline_claims", *features)
    payment = dues(space, payer)
    with commit(execute=True):
        claim = submit_claim(payment, claimant=payer, reference="UTR123456789", paid_on=yesterday())
    return space, manager, payer, claim


def online_charge(slug, *features, session=None):
    space, manager, payer = setup(slug, *features)
    payment = dues(space, payer, "100.00", provider=Payment.Provider.STRIPE)
    Payment.objects.filter(pk=payment.pk).update(stripe_checkout_session_id=session or f"cs_{slug}")
    return space, manager, payer, payment


def paid_event(session, event_id, minor, intent):
    return {"id": event_id, "type": "checkout.session.completed", "data": {"object": {
        "id": session, "payment_status": "paid", "payment_intent": intent, "amount_total": minor,
        "currency": "inr"}}}


def test_paid_claim_received_reaches_exact_staff_once_and_a_refused_claim_none(django_capture_on_commit_callbacks):
    space, manager, payer = setup("npd-claim-rcv", "billing.offline_claims")
    second = second_staff(space, "npd-claim-rcv")
    payment = dues(space, payer)
    with django_capture_on_commit_callbacks(execute=True):
        claim = submit_claim(payment, claimant=payer, reference="UTR123456789", paid_on=yesterday())
    expected = staff_rows(LEDGER_SOURCE, claim, manager, second)
    assert envelopes(space, "paid_claim_received") == expected
    with django_capture_on_commit_callbacks(execute=True), pytest.raises(ClaimConflict) as refused:
        submit_claim(payment, claimant=payer, reference="UTR999999999", paid_on=yesterday())
    assert refused.value.detail["code"] == "claim_exists"
    assert envelopes(space, "paid_claim_received") == expected


def test_paid_claim_confirmed_tells_only_the_payer_once_and_a_second_decision_none(django_capture_on_commit_callbacks):
    space, manager, payer, claim = pending_claim("npd-claim-ok", django_capture_on_commit_callbacks)
    with django_capture_on_commit_callbacks(execute=True):
        confirm_claim(actor=manager, makerspace_id=space.pk, claim_id=claim.pk)
    expected = member_rows(LEDGER_SOURCE, claim, payer)
    assert envelopes(space, "paid_claim_confirmed") == expected
    assert envelopes(space, "paid_claim_rejected") == []
    with django_capture_on_commit_callbacks(execute=True), pytest.raises(ClaimConflict) as refused:
        confirm_claim(actor=manager, makerspace_id=space.pk, claim_id=claim.pk)
    assert refused.value.detail["code"] == "claim_decided"
    with django_capture_on_commit_callbacks(execute=True), pytest.raises(ClaimConflict) as flipped:
        reject_claim(actor=manager, makerspace_id=space.pk, claim_id=claim.pk, note="Too late")
    assert flipped.value.detail["code"] == "claim_decided"
    assert envelopes(space, "paid_claim_confirmed") == expected
    assert envelopes(space, "paid_claim_rejected") == []


def test_paid_claim_rejected_tells_only_the_payer_once_and_a_second_decision_none(django_capture_on_commit_callbacks):
    space, manager, payer, claim = pending_claim("npd-claim-no", django_capture_on_commit_callbacks)
    with django_capture_on_commit_callbacks(execute=True):
        reject_claim(actor=manager, makerspace_id=space.pk, claim_id=claim.pk, note="Not in our account")
    expected = member_rows(LEDGER_SOURCE, claim, payer)
    assert envelopes(space, "paid_claim_rejected") == expected
    assert envelopes(space, "paid_claim_confirmed") == []
    with django_capture_on_commit_callbacks(execute=True), pytest.raises(ClaimConflict) as refused:
        reject_claim(actor=manager, makerspace_id=space.pk, claim_id=claim.pk)
    assert refused.value.detail["code"] == "claim_decided"
    with django_capture_on_commit_callbacks(execute=True), pytest.raises(ClaimConflict) as flipped:
        confirm_claim(actor=manager, makerspace_id=space.pk, claim_id=claim.pk)
    assert flipped.value.detail["code"] == "claim_decided"
    assert envelopes(space, "paid_claim_rejected") == expected
    assert envelopes(space, "paid_claim_confirmed") == []


def test_settlement_awaiting_confirmation_reaches_only_the_confirmers_once_and_a_second_proposal_none(
        django_capture_on_commit_callbacks):
    space, manager, payer = setup("npd-checker", "billing.maker_checker")
    second = second_staff(space, "npd-checker")
    payment = dues(space, payer)
    with django_capture_on_commit_callbacks(execute=True):
        mark_offline(payment, manager, settlement_details(reference="CASH-7"))
    proposal = SettlementConfirmation.objects.get(payment=payment)
    # Decision 623: the staff member who proposed it is not told; the confirmers are.
    expected = staff_rows(LEDGER_SOURCE, proposal, second)
    assert envelopes(space, "settlement_awaiting_confirmation") == expected
    assert manager.pk not in {row[0] for row in envelopes(space, "settlement_awaiting_confirmation")}
    with django_capture_on_commit_callbacks(execute=True), pytest.raises(ConfirmationConflict) as refused:
        mark_offline(payment, manager, settlement_details(reference="CASH-8"))
    assert refused.value.detail["code"] == "settlement_awaiting_confirmation"
    assert SettlementConfirmation.objects.filter(payment=payment).count() == 1
    assert envelopes(space, "settlement_awaiting_confirmation") == expected


def test_capture_flagged_reaches_exact_staff_once_and_replay_or_a_matching_capture_none(
        django_capture_on_commit_callbacks):
    space, manager, payer, payment = online_charge("npd-flag", "billing.capture_flags")
    second = second_staff(space, "npd-flag")
    short = paid_event("cs_npd-flag", "evt_short", 9000, "pi_npd-flag")
    with django_capture_on_commit_callbacks(execute=True):
        apply_webhook_event(space, short)
    flag = PaymentCaptureFlag.objects.get(payment=payment)
    expected = staff_rows(LEDGER_SOURCE, flag, manager, second)
    assert envelopes(space, "capture_flagged") == expected
    with django_capture_on_commit_callbacks(execute=True):
        apply_webhook_event(space, short)
    assert PaymentCaptureFlag.objects.count() == 1 and envelopes(space, "capture_flagged") == expected
    exact = dues(space, payer, "100.00", provider=Payment.Provider.STRIPE)
    Payment.objects.filter(pk=exact.pk).update(stripe_checkout_session_id="cs_npd-flag-exact")
    with django_capture_on_commit_callbacks(execute=True):
        apply_webhook_event(space, paid_event("cs_npd-flag-exact", "evt_exact", 10000, "pi_npd-flag-exact"))
    assert not PaymentCaptureFlag.objects.filter(payment=exact).exists()
    assert envelopes(space, "capture_flagged") == expected


def test_dispute_opened_reaches_exact_staff_once_and_replay_or_a_status_update_none(django_capture_on_commit_callbacks):
    space, manager, _payer, _payment = online_charge("npd-disp", "billing.capture_flags", "billing.disputes")
    second = second_staff(space, "npd-disp")
    with django_capture_on_commit_callbacks(execute=True):
        apply_webhook_event(space, paid_event("cs_npd-disp", "evt_paid", 10000, "pi_npd-disp"))
    assert envelopes(space, "dispute_opened") == []
    opened = {"id": "evt_dp1", "type": "charge.dispute.created", "data": {"object": {
        "id": "dp_npd", "payment_intent": "pi_npd-disp", "status": "needs_response", "amount": 10000,
        "currency": "inr", "reason": "fraudulent"}}}
    with django_capture_on_commit_callbacks(execute=True):
        apply_webhook_event(space, opened)
    dispute = PaymentDispute.objects.get()
    expected = staff_rows(LEDGER_SOURCE, dispute, manager, second)
    assert envelopes(space, "dispute_opened") == expected
    with django_capture_on_commit_callbacks(execute=True):
        apply_webhook_event(space, opened)
    closed = {"id": "evt_dp2", "type": "charge.dispute.closed", "data": {"object": {
        "id": "dp_npd", "payment_intent": "pi_npd-disp", "status": "lost", "amount": 10000, "currency": "inr"}}}
    with django_capture_on_commit_callbacks(execute=True):
        apply_webhook_event(space, closed)
    assert PaymentDispute.objects.get().status == "lost" and PaymentDispute.objects.count() == 1
    assert envelopes(space, "dispute_opened") == expected
