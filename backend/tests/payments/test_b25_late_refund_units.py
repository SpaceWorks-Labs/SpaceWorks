"""backend-B25-r4 F1: the real `Refund.save` books a released refund the provider made after all. No database."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.core.exceptions import ValidationError
from django.db import models

from apps.payments.models import Payment, Refund

STORED = {"status": "failed", "amount": Decimal("10.00"), "currency": "usd", "external_refund_id": None,
          "payment_id": 7, "provider": "stripe", "capture_payment_key": "", "request_key_hash": ""}


def _save(monkeypatch, stored, **changes):
    values = {"status": "succeeded", "amount": Decimal("10.00"), "currency": "usd", "external_refund_id": "re_1",
              "provider": "stripe", **changes}
    refunds = Mock()
    refunds.filter.return_value.values.return_value.first.return_value = stored
    payments = Mock()
    payments.filter.return_value.only.return_value.first.return_value = SimpleNamespace(currency="usd")
    written = Mock()
    monkeypatch.setattr(Refund, "objects", refunds)
    monkeypatch.setattr(Payment, "objects", payments)
    monkeypatch.setattr(Refund, "full_clean", lambda self: self.clean())
    monkeypatch.setattr(Refund, "counted_total", classmethod(lambda cls, *a, **k: Decimal("10.00")))
    monkeypatch.setattr("apps.payments.refund_policy.refund_principal", lambda *a: Decimal("10.00"))
    monkeypatch.setattr(models.Model, "save", written)
    Refund(pk=3, payment_id=7, **values).save()
    return written


def test_a_released_refund_is_booked_even_when_a_second_one_was_sent(monkeypatch):
    assert _save(monkeypatch, STORED).called  # the balance is already used up: the money has left anyway


@pytest.mark.parametrize(("stored", "changes"), [
    ({**STORED, "status": "succeeded"}, {"status": "failed"}),
    (STORED, {"amount": Decimal("9.00")}),
    (STORED, {"currency": "inr"}),
    ({**STORED, "external_refund_id": "re_0"}, {}),
    (STORED, {"external_refund_id": None}),
])
def test_nothing_else_about_a_settled_refund_changes(monkeypatch, stored, changes):
    with pytest.raises(ValidationError):
        _save(monkeypatch, stored, **changes)


def test_any_other_save_still_keeps_the_balance_limit(monkeypatch):
    with pytest.raises(ValidationError, match="exceed"):
        _save(monkeypatch, {**STORED, "status": "pending"})
