"""line-web-04a-r6 F2: a waived shop order still counts as an order and its units as sold, but took no money: it adds
nothing to sales, tax, a month, an item's sales or the online method. Database-free: the settlements query is stubbed
and the orders carry the status `paid_orders` annotates."""

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from apps.operations import reports_shop
from apps.payments.constants import money_taken


def _order(pk, amount, status):
    line = SimpleNamespace(label="Mug", quantity=2, line_total=Decimal(amount))
    return SimpleNamespace(pk=pk, channel="online", amount_due=Decimal(amount), tax_total=Decimal("10"),
                           paid_at=datetime(2026, 12, 19, 12, 30, tzinfo=timezone.utc),
                           lines=SimpleNamespace(all=lambda: [line]), report_payment_status=status)


def test_a_waived_order_counts_as_an_order_but_not_as_money():
    orders = [_order(1, "500", "waived"), _order(2, "200", "paid_online")]
    with mock.patch("apps.payments.models.ManualSettlement.objects.filter", return_value=[]):
        summary = reports_shop._currency_summary(SimpleNamespace(timezone="UTC"), "inr", orders, [])
    assert summary["totals"] == {"orders": 2, "sales": Decimal("200"), "refunds": Decimal("0"), "net": Decimal("200"),
                                 "tax": Decimal("10")}
    assert summary["by_method"] == [{"method": "online", "amount": Decimal("200")}]
    assert summary["by_channel"] == [{"channel": "online", "orders": 2, "sales": Decimal("200")}]
    assert summary["by_month"] == [{"month": "2026-12", "sales": Decimal("200"), "refunds": Decimal("0")}]
    assert summary["top_items"] == [{"label": "Mug", "quantity": 4, "sales": Decimal("200")}]


def test_the_one_rule_for_money_taken():
    assert [money_taken(status) for status in ("paid_online", "paid_offline", "waived", "pending", None)] == [
        True, True, False, False, False]
    assert reports_shop.taken(SimpleNamespace(report_payment_status=None)) is True  # before the ledger, as before
