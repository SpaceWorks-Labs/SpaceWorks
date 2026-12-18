"""Exact proposal, receipt and claim contracts for two-person settlement decisions."""

from datetime import date
from unittest.mock import Mock

import pytest
from django.db import transaction
from django.utils import translation

from apps.audit.models import AuditLog
from apps.payments import maker_checker, offline_claims
from apps.payments.models import ManualSettlement, Payment, PaymentClaim, SettlementConfirmation
from tests.l5_local.helpers import dues, setup
from tests.payments.account_helpers import make_payer
from tests.return_helpers import make_member, settlement_details

pytestmark = pytest.mark.django_db


def _assert_payment_audit(payment, actor, action, meta):
    rows = AuditLog.objects.filter(action=action, target_id=str(payment.pk))
    assert list(rows.values_list("action", "makerspace_id", "target_type", "target_id", "actor_id", "meta")) == [
        (action, payment.makerspace_id, "payments.payment", str(payment.pk), actor.pk, meta),
    ]


@pytest.fixture
def claimed_proposal():
    space, maker, payer = setup("mut-final-claim", "billing.maker_checker", "billing.offline_claims")
    checker = make_member("mut-final-checker", space)
    payment = dues(space, payer, provider=Payment.Provider.UNCLAIMED)
    claim = offline_claims.submit_claim(
        payment, claimant=payer, reference="UTR-MUT-FINAL", paid_on=date(2025, 11, 19),
    )
    offline_claims.confirm_claim(actor=maker, makerspace_id=space.pk, claim_id=claim.pk)
    claim.refresh_from_db()
    proposal = SettlementConfirmation.objects.get(claim=claim, payment=payment)
    assert claim.status == PaymentClaim.Status.AWAITING_CONFIRMATION
    assert proposal.status == SettlementConfirmation.Status.AWAITING
    return payment, maker, checker, claim, proposal


def test_confirmation_conflict_has_exact_detail_and_code(claimed_proposal):
    payment, maker, _, _, proposal = claimed_proposal
    message = "A second person must confirm a settlement you recorded."
    expected = {"detail": message, "code": "self_confirmation"}
    conflict = maker_checker.ConfirmationConflict(message, "self_confirmation")
    assert (conflict.status_code, conflict.detail) == (409, expected)

    with translation.override("en"), pytest.raises(maker_checker.ConfirmationConflict) as refusal:
        maker_checker.confirm(actor=maker, makerspace_id=payment.makerspace_id, confirmation_id=proposal.pk)

    assert type(refusal.value) is maker_checker.ConfirmationConflict
    assert (refusal.value.status_code, refusal.value.detail) == (409, expected)
    proposal.refresh_from_db()
    assert proposal.status == SettlementConfirmation.Status.AWAITING
    assert ManualSettlement.objects.filter(payment=payment).count() == 0


def test_propose_returns_both_confirmations_in_input_order_and_audits_each():
    space, maker, payer = setup("mut-final-propose", "billing.maker_checker")
    first = dues(space, payer)
    second = dues(space, make_payer("mut-final-propose-second-payer", space))
    details = settlement_details(method=ManualSettlement.Method.BANK_TRANSFER, reference="BANK-MUT-FINAL")

    with transaction.atomic():
        locked = Payment.objects.select_for_update().in_bulk([first.pk, second.pk])
        result = maker_checker.propose([locked[second.pk], locked[first.pk]], maker, details)

    second_row = SettlementConfirmation.objects.get(payment=second)
    first_row = SettlementConfirmation.objects.get(payment=first)
    assert type(result) is list
    assert [row.pk for row in result] == [second_row.pk, first_row.pk]
    for row, payment in zip(result, (second, first), strict=True):
        assert type(row) is SettlementConfirmation
        assert (row.payment_id, row.status, row.proposed_by_id) == (
            payment.pk, SettlementConfirmation.Status.AWAITING, maker.pk,
        )
        assert row.method == ManualSettlement.Method.BANK_TRANSFER
        _assert_payment_audit(payment, maker, "payment.settlement_awaiting_confirmation", {
            "confirmation_id": row.pk,
            "method": ManualSettlement.Method.BANK_TRANSFER,
        })
    assert list(Payment.objects.filter(pk__in=[first.pk, second.pk]).order_by("pk").values_list(
        "status", flat=True
    )) == [Payment.Status.PENDING, Payment.Status.PENDING]


def test_confirm_copies_receipt_fields_audits_and_finishes_linked_claim(monkeypatch, claimed_proposal):
    payment, maker, checker, claim, proposal = claimed_proposal
    finish_claim = Mock(wraps=offline_claims.finish_claim)
    monkeypatch.setattr(offline_claims, "finish_claim", finish_claim)

    result = maker_checker.confirm(
        actor=checker, makerspace_id=payment.makerspace_id, confirmation_id=proposal.pk,
    )

    assert type(result) is SettlementConfirmation
    assert result.pk == proposal.pk
    receipt = ManualSettlement.objects.get(payment=payment)
    assert type(receipt) is ManualSettlement
    assert (receipt.method, receipt.reference, receipt.received_at) == (
        proposal.method, proposal.reference, proposal.received_at,
    )
    assert (receipt.amount, receipt.currency, receipt.recorded_by_id) == (payment.amount, payment.currency, maker.pk)
    proposal.refresh_from_db()
    assert (proposal.status, proposal.decided_by_id, proposal.settlement_id) == (
        SettlementConfirmation.Status.CONFIRMED, checker.pk, receipt.pk,
    )
    _assert_payment_audit(payment, checker, "payment.settlement_confirmed", {
        "confirmation_id": proposal.pk,
        "settlement_id": receipt.pk,
    })
    finish_claim.assert_called_once_with(claim, checker, confirmed=True)
    assert finish_claim.call_args.kwargs["confirmed"] is True
    claim.refresh_from_db()
    assert (claim.status, claim.decided_by_id, claim.decision_note) == (PaymentClaim.Status.CONFIRMED, checker.pk, "")
    # The maker's confirmation recorded the claim as awaiting a second person; the checker's records it done.
    assert list(AuditLog.objects.filter(action="payment.paid_claim_confirmed", target_id=str(payment.pk)).order_by(
        "pk").values_list("action", "makerspace_id", "target_type", "target_id", "actor_id", "meta")) == [
        ("payment.paid_claim_confirmed", payment.makerspace_id, "payments.payment", str(payment.pk), maker.pk,
         {"claim_id": claim.pk, "awaiting_confirmation": True}),
        ("payment.paid_claim_confirmed", payment.makerspace_id, "payments.payment", str(payment.pk), checker.pk,
         {"claim_id": claim.pk, "awaiting_confirmation": False}),
    ]
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PAID_OFFLINE


_NOTE_500 = "abcde" * 100


@pytest.mark.parametrize(
    ("note", "expected_note", "expected_length", "expected_claim_length"),
    [
        (f" \t{_NOTE_500}X \n", _NOTE_500, 500, 300),
        (_NOTE_500, _NOTE_500, 500, 300),
        (None, "", 0, 0),
    ],
    ids=["trim-and-truncate-501", "preserve-500", "none"],
)
def test_reject_normalizes_note_audits_and_finishes_linked_claim(
    monkeypatch, claimed_proposal, note, expected_note, expected_length, expected_claim_length,
):
    payment, _, checker, claim, proposal = claimed_proposal
    finish_claim = Mock(wraps=offline_claims.finish_claim)
    monkeypatch.setattr(offline_claims, "finish_claim", finish_claim)

    result = maker_checker.reject(
        actor=checker, makerspace_id=payment.makerspace_id, confirmation_id=proposal.pk, note=note,
    )

    assert type(result) is SettlementConfirmation
    assert result.pk == proposal.pk
    proposal.refresh_from_db()
    assert (proposal.status, proposal.decided_by_id, proposal.settlement_id) == (
        SettlementConfirmation.Status.REJECTED, checker.pk, None,
    )
    assert len(proposal.decision_note) == expected_length
    assert proposal.decision_note == expected_note
    _assert_payment_audit(payment, checker, "payment.settlement_rejected", {"confirmation_id": proposal.pk})
    finish_claim.assert_called_once_with(claim, checker, confirmed=False, note=proposal.decision_note)
    assert finish_claim.call_args.kwargs["confirmed"] is False
    claim.refresh_from_db()
    assert (claim.status, claim.decided_by_id) == (PaymentClaim.Status.REJECTED, checker.pk)
    assert len(claim.decision_note) == expected_claim_length
    assert claim.decision_note == expected_note[:300]
    _assert_payment_audit(payment, checker, "payment.paid_claim_rejected", {"claim_id": claim.pk})
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PENDING
    assert ManualSettlement.objects.filter(payment=payment).count() == 0
