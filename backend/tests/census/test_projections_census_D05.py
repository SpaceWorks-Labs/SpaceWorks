"""Fiscal apportionment, session display and frozen settlement comparisons."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from apps.events.services_preflight import _matches_order_amount
from apps.machines.serializers_sessions import MemberSessionSerializer
from apps.operations.reports_bookkeeping_fy import _split_by_fy

pytestmark = pytest.mark.area_payments_ledger


@pytest.mark.parametrize("currency,first,last", [("usd", "0.50", "0.50"),
    ("kwd", "0.50", "0.50"), ("jpy", "1", "0")])
def test_financial_year_split_preserves_each_currency_total(currency, first, last):
    space = NS(timezone="UTC", financial_year_start_month=4)
    start = datetime(2026, 3, 31, tzinfo=timezone.utc)
    end = start + timedelta(days=2)
    result = _split_by_fy(space, Decimal(1), currency, start, end)
    assert result == {date(2025, 4, 1): Decimal(first), date(2026, 4, 1): Decimal(last)}
    assert sum(result.values()) == Decimal(1)
    assert _split_by_fy(space, Decimal(0), currency, start, end) == {
        date(2025, 4, 1): Decimal(0), date(2026, 4, 1): Decimal(0)}


@pytest.mark.parametrize("currency,raw,expected", [("usd", "1.235", "1.24"),
    ("kwd", "1.235", "1.24"), ("jpy", "9.500", "10")])
def test_session_display_uses_the_frozen_rate_currency(currency, raw, expected):
    class SessionSerializer(MemberSessionSerializer):
        def get_minutes(self, obj):
            return 60
    serializer = SessionSerializer()
    obj = NS(pk=1, billable=True, service_request_id=None, quote_snapshot={"currency": currency,
        "mode": "paid", "lines": [{"component": "time", "unit_amount": raw, "source": "default"}]})
    assert Decimal(serializer.get_amount(obj)) == Decimal(expected)
    obj.quote_snapshot["lines"] = []
    assert Decimal(serializer.get_amount(obj)) == Decimal(0)


@pytest.mark.parametrize("currency,raw,expected", [("usd", "1.235", "1.24"),
    ("kwd", "1.235", "1.24"), ("jpy", "9.500", "10")])
def test_paid_order_comparison_uses_immutable_tax_and_rounded_entered_amount(currency, raw, expected):
    order = NS(currency=currency, total=Decimal(raw))
    payment = NS(amount=Decimal(expected), tax_snapshot=None)
    assert _matches_order_amount(order, payment) is True
    payment.amount += 1
    assert _matches_order_amount(order, payment) is False
    payment.tax_snapshot = {"currency": currency, "entered_amount": expected,
                            "figures": {"gross": str(payment.amount)}}
    assert _matches_order_amount(order, payment) is True
    payment.tax_snapshot["currency"] = "jpy" if currency != "jpy" else "kwd"
    assert _matches_order_amount(order, payment) is False


@pytest.mark.parametrize("currency", ("usd", "kwd", "jpy"))
@pytest.mark.parametrize("minutes,band,gross", [(120, "full", "10"), (60, "partial", "5"), (0, "none", "0")])
def test_timed_refund_policy_computes_zero_partial_and_full(currency, minutes, band, gross):
    from apps.payments.refund_policy import _timed_band
    starts = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result, amount, facts = _timed_band(NS(amount=Decimal(10), currency=currency),
        NS(full_before_minutes=120, partial_before_minutes=60, partial_percent=50), starts,
        starts - timedelta(minutes=minutes))
    assert (result, amount, facts["minutes_before_start"]) == (band, Decimal(gross), minutes)


def test_donor_and_price_drop_totals_keep_currency_labels():
    from apps.payments.donations.views_staff_area import donors
    from apps.payments.price_drop.preview import Collector
    at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    gifts = [NS(pk=int(value), donor_id=1, donor_email="member@example.test", donor_name="Member", status="paid",
                currency=currency, amount=Decimal(value), recognize_publicly=False, created_at=at)
             for currency, value in [("usd", 1), ("kwd", 2), ("jpy", 300)]]
    result = donors(gifts, set(), masked=False)
    assert len(result) == 1
    assert result[0]["totals"] == {"usd": "1", "kwd": "2", "jpy": "300"}
    class Item:
        def __init__(self, currency, difference):
            self.payment, self.difference = NS(currency=currency), Decimal(difference)

        def as_json(self):
            return {"currency": self.payment.currency, "difference": str(self.difference)}
    collector = Collector()
    collector.items = [Item("usd", 1), Item("kwd", 2), Item("jpy", 300)]
    assert collector.report()["totals"] == [{"currency": "jpy", "difference": "300"},
        {"currency": "kwd", "difference": "2"}, {"currency": "usd", "difference": "1"}]
