"""B14-F2 without a database: a settled provider refund answers a late failure with an amendment."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

from apps.payments import services_refund_cases, services_refunds
from apps.payments.models import Payment, Refund


def _settle(monkeypatch, *, recorded, reported):
    payment = SimpleNamespace(makerspace_id=1, makerspace=None)
    row = SimpleNamespace(pk=3, payment=payment, payment_id=2, status=recorded, external_refund_id="re_1",
                          amount=Decimal("4.00"), save=Mock())
    objects = Mock()
    objects.select_for_update.return_value.select_related.return_value.get.return_value = row
    monkeypatch.setattr(Refund, "objects", objects)
    monkeypatch.setattr(Payment, "objects", Mock())
    monkeypatch.setattr(services_refunds.transaction, "atomic", lambda *a, **k: nullcontext())
    monkeypatch.setattr(services_refunds, "lock_makerspace", create_autospec(services_refunds.lock_makerspace, return_value=None))
    monkeypatch.setattr(services_refund_cases, "approved_cases_for_refund", lambda pk: [])
    record = Mock()
    monkeypatch.setattr(services_refunds, "record_late_failure", record)
    services_refunds.settle_refund(row, external_refund_id="re_1", status=reported, actor=None)
    return row, record


def test_late_failure_is_recorded_and_the_settled_row_is_left_alone(monkeypatch):
    row, record = _settle(monkeypatch, recorded=Refund.Status.SUCCEEDED, reported=Refund.Status.FAILED)
    record.assert_called_once_with(row, [], actor=None)
    row.save.assert_not_called()


def test_a_late_success_never_revives_a_failed_refund(monkeypatch):
    _, record = _settle(monkeypatch, recorded=Refund.Status.FAILED, reported=Refund.Status.SUCCEEDED)
    record.assert_not_called()
