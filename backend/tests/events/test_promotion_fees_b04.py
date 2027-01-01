"""B04 F6/F9: promotion restores the entry fee the publish closed, and is the full manager's action."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.events import event_authority, programme_charges
from apps.events.judging import shortlist_seam
from apps.events.submissions import entry_fees, promotion_fees, stage_promotion
from apps.events.submissions.errors import SubmissionError
from apps.events.submissions.models_stages import SubmissionStage
from apps.payments import refund_policy, services_refund_cases
from apps.payments.models import Payment, RefundCase


def _setup(monkeypatch, status, *, balance=10, decided=False):
    payment = SimpleNamespace(status=status, amount=10, pk=1)
    raised, voided = Mock(), Mock()
    monkeypatch.setattr(programme_charges, "find_charge", lambda *args, **_more: payment)
    monkeypatch.setattr(programme_charges, "raise_charge", raised)
    monkeypatch.setattr(promotion_fees, "entry_fee", lambda event: 10)
    monkeypatch.setattr(services_refund_cases, "void_reversed_due_case", voided)
    monkeypatch.setattr(refund_policy, "unrefunded_balance", lambda row, **_more: balance)
    cases = Mock()
    cases.filter.return_value.exists.return_value = decided
    monkeypatch.setattr(RefundCase, "objects", cases)
    project = SimpleNamespace(pk=7, team=SimpleNamespace(leader="leader"))
    return raised, voided, lambda: promotion_fees.reopen_entry_fees(event=object(), projects=[project], actor="staff")


def test_a_voided_fee_is_raised_again(monkeypatch):
    raised, voided, run = _setup(monkeypatch, Payment.Status.CANCELED)
    assert run() == []
    assert raised.call_args.kwargs["subject_id"] == 7 and raised.call_args.kwargs["member"] == "leader"
    voided.assert_not_called()


def test_an_open_refund_case_is_withdrawn_and_a_refunded_fee_is_reported(monkeypatch):
    raised, voided, run = _setup(monkeypatch, Payment.Status.PAID_OFFLINE)
    assert run() == []
    assert voided.call_args.kwargs["reason_code"] == "not_shortlisted"
    raised.assert_not_called()
    _raised, _voided, run = _setup(monkeypatch, Payment.Status.PAID_OFFLINE, balance=0)
    assert run() == [7]


def test_promotion_needs_the_full_event_manager(monkeypatch):
    port = Mock()
    port.locked.return_value = nullcontext(SimpleNamespace(event=object()))
    monkeypatch.setattr(stage_promotion, "boundary", lambda: port)
    monkeypatch.setattr(event_authority, "require", Mock(side_effect=PermissionDenied()))
    with pytest.raises(PermissionDenied):
        stage_promotion.promote_next(actor=SimpleNamespace(pk=1), event_id=1, stage_id=2,
                                     values={"withdrawn_submission_id": 3, "operation_id": "x"})
    port.receipt.assert_not_called()


@pytest.mark.parametrize("state,out,code", [
    ("withdrawn", [], "invalid_transition"),
    ("submitted", [7], "not_shortlisted"),
])
def test_a_leader_who_is_out_cannot_raise_the_voided_fee_again(monkeypatch, state, out, code):
    monkeypatch.setattr(programme_charges, "find_charge",
                        lambda *args, **kwargs: SimpleNamespace(status=Payment.Status.CANCELED))
    monkeypatch.setattr(shortlist_seam, "not_shortlisted_project_ids", lambda event, **kwargs: out)
    monkeypatch.setattr(SubmissionStage.objects, "filter", lambda **kwargs: [])
    with pytest.raises(SubmissionError) as refused:
        entry_fees._require_still_in(SimpleNamespace(pk=1), SimpleNamespace(pk=7, state=state))
    assert refused.value.code == code


def test_a_fee_that_is_still_owed_is_answered_as_before(monkeypatch):
    monkeypatch.setattr(programme_charges, "find_charge",
                        lambda *args, **kwargs: SimpleNamespace(status=Payment.Status.PENDING))
    entry_fees._require_still_in(SimpleNamespace(pk=1), SimpleNamespace(pk=7, state="withdrawn"))


def test_a_repeated_promotion_still_names_the_refunded_fees(monkeypatch):
    from apps.events.submissions import stage_shortlists
    from apps.events.submissions.boundary_adapter import ProgrammeReceipts

    receipts, stored = ProgrammeReceipts(), Mock()
    monkeypatch.setattr(receipts, "model", lambda: stored, raising=False)
    receipts.store_receipt(event_id=1, actor_id=1, operation_id="x", digest="d",
                           result={"id": 9, "entries": ["private"], "fee_refunded_submission_ids": [7]})
    kept = stored.objects.create.call_args.kwargs["response_reference"]
    assert kept == {"id": 9, "fee_refunded_submission_ids": [7]}

    port = Mock()
    port.locked.return_value = nullcontext(SimpleNamespace(event=object()))
    port.receipt.return_value = kept
    monkeypatch.setattr(stage_promotion, "boundary", lambda: port)
    monkeypatch.setattr(event_authority, "require", Mock())
    monkeypatch.setattr(stage_shortlists, "_stage", lambda event, pk, **_more: pk)
    monkeypatch.setattr(stage_shortlists, "projection", lambda event, stage: {"entries": []})
    again = stage_promotion.promote_next(actor=SimpleNamespace(pk=1), event_id=1, stage_id=2,
                                         values={"withdrawn_submission_id": 3, "operation_id": "x"})
    assert again == {"entries": [], "fee_refunded_submission_ids": [7]}
    port.store_receipt.assert_not_called()
