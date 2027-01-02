"""B14-F1 without a database: a plan price drop is compared before tax and refunded with its tax."""
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.makerspaces.membership_plan_types import TermKind
from apps.makerspaces.models import MembershipTerm
from apps.payments.price_drop import find_membership, shares

# (tax snapshot, amount charged for an entered price of 1000, money owed for a drop to 900)
TAXES = {
    "exclusive": ({"entered_amount": "1000.00"}, "1180.00", "118.00"),
    "inclusive": ({"entered_amount": "1000.00"}, "1000.00", "100.00"),
    "none": (None, "1000.00", "100.00"),
}


def _find(monkeypatch, *, term, snapshot, amount, price, balance=None):
    plan = SimpleNamespace(pk=2, makerspace=SimpleNamespace(timezone="UTC"), currency="usd", name="Plan",
                           amount=Decimal(price), renewal_price=Decimal(price))
    payment = SimpleNamespace(pk=3, currency="usd", amount=Decimal(amount), tax_snapshot=snapshot)
    row = SimpleNamespace(pk=1, renewed_from_id=None, admission_request_id=None, currency="usd",
                          price=Decimal("1000"), kind=TermKind.NEW,
                          starts_at=datetime(2100, 1, 1, tzinfo=timezone.utc),
                          ends_at=datetime(2101, 1, 1, tzinfo=timezone.utc))
    upcoming, running = Mock(), Mock()
    upcoming.order_by.return_value = [row] if term == "upcoming" else []
    running.order_by.return_value = [row] if term == "running" else []
    monkeypatch.setattr(MembershipTerm.objects, "filter", Mock(side_effect=[upcoming, running]))
    monkeypatch.setattr(find_membership, "_paid", lambda *args: payment)
    monkeypatch.setattr(find_membership, "_credited", lambda *args: Decimal(0))
    monkeypatch.setattr("apps.makerspaces.membership_plan_types.price_for", lambda plan, kind: Decimal(price))
    monkeypatch.setattr(shares, "prior_shares", lambda payment, item: [])
    monkeypatch.setattr(shares, "refundable_balance", lambda payment: Decimal(balance or amount))
    return find_membership.find_membership(plan)


@pytest.mark.parametrize("term", ["upcoming", "running"])
@pytest.mark.parametrize("tax", TAXES)
def test_the_drop_is_refunded_with_the_tax_charged_on_it(monkeypatch, term, tax):
    snapshot, amount, owed = TAXES[tax]
    result, = _find(monkeypatch, term=term, snapshot=snapshot, amount=amount, price="900")
    assert result.difference == Decimal(owed)


@pytest.mark.parametrize("term", ["upcoming", "running"])
@pytest.mark.parametrize("tax", TAXES)
def test_an_unchanged_price_owes_nothing(monkeypatch, term, tax):
    snapshot, amount, _ = TAXES[tax]
    assert _find(monkeypatch, term=term, snapshot=snapshot, amount=amount, price="1000") == []


@pytest.mark.parametrize("term", ["upcoming", "running"])
def test_a_partly_refunded_charge_is_capped_at_what_is_left(monkeypatch, term):
    snapshot, amount, _ = TAXES["exclusive"]
    result, = _find(monkeypatch, term=term, snapshot=snapshot, amount=amount, price="900", balance="50.00")
    assert result.difference == Decimal("50.00")
