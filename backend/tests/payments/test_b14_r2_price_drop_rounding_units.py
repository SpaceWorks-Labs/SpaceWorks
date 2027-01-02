"""B14 r2 F6 without a database: a full price drop owes back the whole charge, tax included."""
from decimal import Decimal
from types import SimpleNamespace

from apps.payments.price_drop import shares


def test_a_drop_to_nothing_owes_every_minor_unit(monkeypatch):
    monkeypatch.setattr(shares, "refundable_balance", lambda payment: payment.amount)
    payment = SimpleNamespace(amount=Decimal("590.11"), currency="inr",
                              refund_cases=SimpleNamespace(all=lambda: []))
    result = shares.by_total(payment, "membership_charge:1", before=Decimal("500.09"), after=Decimal("0"),
                             charged_for=Decimal("500.09"))
    assert result == (Decimal("500.09"), Decimal("590.11"))
