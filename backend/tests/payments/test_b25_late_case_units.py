"""backend-B25-r5 F1: the late branch of the real `settle_refund` closes the released case. No database."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

from apps.payments import refund_dispatch_lookup, services_refund_cases, services_refunds
from apps.payments.models import Payment, Refund, RefundCase


def test_a_released_case_is_closed_by_the_late_refund(monkeypatch):
    refund = SimpleNamespace(pk=3, payment_id=7, payment=SimpleNamespace(makerspace_id=1, makerspace=None, pk=7),
                             external_refund_id=None, status=Refund.Status.FAILED, amount=40, currency="usd",
                             save=Mock())
    case = SimpleNamespace(pk=9, status=RefundCase.Status.APPROVAL_FAILED, save=Mock())
    rows = MagicMock()
    rows.select_for_update.return_value.select_related.return_value.get.return_value = refund
    monkeypatch.setattr(Refund, "objects", rows)
    monkeypatch.setattr(Payment, "objects", MagicMock())
    monkeypatch.setattr(services_refunds.transaction, "atomic", nullcontext)
    monkeypatch.setattr(services_refunds, "lock_makerspace", Mock())
    monkeypatch.setattr(services_refunds.audit, "record", Mock())
    monkeypatch.setattr(services_refunds, "flag_duplicate_refund", Mock())
    monkeypatch.setattr(services_refund_cases, "approved_cases_for_refund", lambda _pk: [])
    monkeypatch.setattr(services_refund_cases, "released_cases_for_refund", lambda _pk: [case])
    monkeypatch.setattr(services_refund_cases, "record_case", Mock())
    monkeypatch.setattr(services_refund_cases, "void_exhausted_cases", Mock())
    notified = Mock()
    monkeypatch.setattr(services_refund_cases, "notify_approved", notified)
    monkeypatch.setattr("apps.payments.documents.issue_credit_note", Mock())
    monkeypatch.setattr("apps.payments.notifications.notify_payment", Mock())

    services_refunds.settle_refund(refund, external_refund_id="re_1", status=Refund.Status.SUCCEEDED, actor=None)

    assert case.status == RefundCase.Status.APPROVED
    notified.assert_called_once_with([case])


def test_the_same_amount_sent_again_is_flagged_against_its_case(monkeypatch):
    payment = SimpleNamespace(pk=7, makerspace=None)
    refund = SimpleNamespace(pk=3, payment=payment, capture_payment_key="", amount=40, currency="usd",
                             last_sent_at="2026-01-01")
    refunds, cases, record = MagicMock(), MagicMock(), Mock()
    refunds.filter.return_value.exclude.return_value.order_by.return_value.first.return_value = SimpleNamespace(pk=4)
    cases.filter.return_value.values_list.return_value.first.return_value = 9
    monkeypatch.setattr(Refund, "objects", refunds)
    monkeypatch.setattr(RefundCase, "objects", cases)
    monkeypatch.setattr(refund_dispatch_lookup.audit, "record", record)

    refund_dispatch_lookup.flag_duplicate_refund(refund, actor=None)

    assert record.call_args.kwargs["meta"]["case_id"] == 9
