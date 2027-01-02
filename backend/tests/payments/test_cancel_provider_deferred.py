"""B03 r2 F7: cancel_pending never calls the provider under its locks. No database."""
from unittest.mock import create_autospec
from types import SimpleNamespace

import pytest

from apps.payments import reconciliation
from apps.payments.models import Payment


@pytest.fixture
def ledger(monkeypatch):
    payment = SimpleNamespace(pk=5, status=Payment.Status.PENDING, subject_type=Payment.SubjectType.EVENT_REGISTRATION,
                              stripe_checkout_session_expired_at=None, save=lambda **_: None,
                              provider="", online_rail="", external_order_id="", stripe_checkout_session_id="",
                              stripe_payment_intent_id="")
    rows = SimpleNamespace(select_for_update=lambda: rows, filter=lambda **_: rows, order_by=lambda *_: rows,
                           first=lambda: payment, get=lambda **_: payment)
    later, audits = [], []
    monkeypatch.setattr(reconciliation, "Payment", SimpleNamespace(
        objects=rows, Status=Payment.Status, SubjectType=Payment.SubjectType))
    monkeypatch.setattr(reconciliation, "lock_makerspaces", create_autospec(reconciliation.lock_makerspaces, return_value=None))
    monkeypatch.setattr(reconciliation.transaction, "on_commit", lambda work, robust=False: later.append(work))
    monkeypatch.setattr(reconciliation.audit, "record", lambda actor, action, **_: audits.append(action))
    monkeypatch.setattr(reconciliation, "_restore_membership_credit", lambda *a: None)
    return SimpleNamespace(payment=payment, later=later, audits=audits)


def cancel(**values):
    return reconciliation.cancel_pending.__wrapped__(
        makerspace=SimpleNamespace(pk=1), subject_type=Payment.SubjectType.EVENT_REGISTRATION, subject_id=2,
        actor=None, **values)


def test_the_charge_is_voided_at_once_and_the_page_closed_after_commit(ledger, monkeypatch):
    calls = []
    monkeypatch.setattr(reconciliation, "_expire_checkout_best_effort", lambda payment, **_: calls.append(payment.pk) or True)
    assert cancel().status == Payment.Status.CANCELED
    assert calls == [] and len(ledger.later) == 1
    ledger.later[0]()
    assert calls == [5] and ledger.audits == ["payment.canceled"]


def test_a_strict_caller_without_a_closed_rail_changes_nothing(ledger, monkeypatch):
    monkeypatch.setattr(reconciliation, "_expire_checkout_best_effort", lambda *a, **k: pytest.fail("provider called"))
    assert cancel(require_checkout_closed=True) is None
    assert ledger.payment.status == Payment.Status.PENDING and ledger.later == []
