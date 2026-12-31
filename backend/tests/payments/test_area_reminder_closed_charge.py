"""A reminder for a charge that nobody can pay any more is refused, and no notice leaves (D04 review r42, F2)."""
from types import SimpleNamespace as NS

import pytest
from django.db import transaction

from apps.payments import area_reminder, checkout_subject, notifications, outstanding, reconciliation
from apps.payments.models import Payment
from apps.payments.pay_links import PayLinkRefused


def test_a_closed_charge_is_not_reminded(monkeypatch):
    payment = NS(pk=7, status=Payment.Status.PENDING, member=NS(email="a@example.test"), makerspace=NS(pk=1),
                 subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST)
    rows = NS(first=lambda: payment, select_for_update=lambda **k: NS(select_related=lambda *names: rows))
    sent, recorded = [], []
    monkeypatch.setattr(transaction.Atomic, "__enter__", lambda self: None)
    monkeypatch.setattr(transaction.Atomic, "__exit__", lambda self, *args: False)
    monkeypatch.setattr(area_reminder, "Payment", NS(objects=NS(filter=lambda **k: rows), Status=Payment.Status))
    monkeypatch.setattr(area_reminder, "lock_makerspaces", lambda ids, **k: None)
    monkeypatch.setattr(reconciliation, "_require_record_authority", lambda actor, payments: None)
    monkeypatch.setattr(checkout_subject, "unplaced_reasons", lambda payments: {})
    monkeypatch.setattr(outstanding, "uncollectable_ids", lambda charges: {payment.pk})
    monkeypatch.setattr(notifications, "notify_payment", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(area_reminder.audit, "record", lambda *a, **k: recorded.append(a))

    with pytest.raises(PayLinkRefused) as refused:
        area_reminder.send_reminder(actor=None, makerspace_id=1, payment_id=payment.pk)

    assert refused.value.detail["code"] == "payment_subject_cancelled"
    assert (sent, recorded) == ([], [])
