"""B04 F6/F9: promotion restores the entry fee the publish closed, and is the full manager's action."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.events import event_authority, programme_charges
from apps.events.submissions import promotion_fees, stage_promotion
from apps.payments import refund_policy, services_refund_cases
from apps.payments.models import Payment, RefundCase


def _setup(monkeypatch, status, *, balance=10, decided=False):
    payment = SimpleNamespace(status=status, amount=10, pk=1)
    raised, voided = Mock(), Mock()
    monkeypatch.setattr(programme_charges, "find_charge", lambda *args: payment)
    monkeypatch.setattr(programme_charges, "raise_charge", raised)
    monkeypatch.setattr(promotion_fees, "entry_fee", lambda event: 10)
    monkeypatch.setattr(services_refund_cases, "void_reversed_due_case", voided)
    monkeypatch.setattr(refund_policy, "refundable_balance", lambda row: balance)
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
