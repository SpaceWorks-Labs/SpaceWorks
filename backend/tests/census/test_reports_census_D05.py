"""Currency labels and real finance grouping; named report rounding regressions."""
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from apps.operations import org_report_fg, reports_completeness_inventory, reports_machine_consumables
from apps.payments import reports_finance_ledger as finance
from apps.payments.finance_rows import COLUMNS, MoneyRow
from tests.census.test_ledger_census_D05 import money_world as money_world

pytestmark = pytest.mark.area_payments_ledger


@pytest.mark.parametrize("area", [None, *finance.AREAS])
def test_every_finance_area_keeps_all_currency_totals_separate(monkeypatch, area):
    domains = finance.AREAS[area] if area else ("general",)
    space = NS(pk=1, timezone="UTC")
    at = datetime(2026, 1, 2, tzinfo=timezone.utc)
    rows = [MoneyRow(at=at, column=column, domain=domains[0], currency=currency, amount=Decimal(value))
            for currency, value in [("usd", 1), ("kwd", 2), ("jpy", 3)] for column in COLUMNS]
    # Replace source rows only: all product grouping and addition code executes.
    monkeypatch.setattr(finance, "_spaces", lambda makerspace_id: [space])
    monkeypatch.setattr(finance, "money_rows", lambda space, date_range, payer_ids: iter(rows))
    monkeypatch.setattr(finance, "_type_names", lambda ids: {})
    if area:
        builder = getattr(finance, "build_" + area.replace("-", "_"))
        result = builder(1)
    else:
        result = finance.build_income_spending(1)
    assert "currency" in result.field_order
    assert [(row["currency"], row["money_in"], row["money_out"], row["net"]) for row in result.records] == [
        ("jpy", Decimal(6), Decimal(9), Decimal(-3)),
        ("kwd", Decimal(4), Decimal(6), Decimal(-2)),
        ("usd", Decimal(2), Decimal(3), Decimal(-1)),
    ]
    assert [{key: row[key] for key in COLUMNS} for row in result.records] == [
        dict.fromkeys(COLUMNS, Decimal(3)), dict.fromkeys(COLUMNS, Decimal(2)), dict.fromkeys(COLUMNS, Decimal(1))]


@pytest.mark.parametrize("currency,expected", [
    pytest.param("jpy", "3"),
    ("usd", "3.33"),
    pytest.param("kwd", "3.333"),
])
def test_organization_arpu_uses_each_row_currency(currency, expected):
    rows = [(1, [{"period": "2026-01", "currency": currency, "plan_id": 1, "plan_name": "Plan",
        "recurring_members": 3, "mrr": Decimal(10), "arr": Decimal(120),
        "churned_members": 0, "reactivated_members": 0}])]
    result = org_report_fg.combine_membership_revenue(rows, limit=None)
    assert len(result) == 1
    assert (result[0]["currency"], result[0]["mrr"], result[0]["arpu"]) == (
        currency, Decimal(10), Decimal(expected))


def test_organization_revenue_never_sums_equal_plan_labels_across_currencies():
    rows = [(1, [{"period": "2026-01", "currency": currency, "plan_id": 1, "plan_name": "Plan",
        "recurring_members": 1, "mrr": Decimal(value), "arr": Decimal(value) * 12,
        "churned_members": 0, "reactivated_members": 0}
        for currency, value in [("jpy", 100), ("kwd", 1)]])]
    result = org_report_fg.combine_membership_revenue(rows, limit=None)
    assert {(row["currency"], row["mrr"], row["arpu"]) for row in result} == {
        ("jpy", Decimal(100), Decimal(100)), ("kwd", Decimal(1), Decimal(1))}


@pytest.mark.parametrize("currency,raw,expected", [
    pytest.param("jpy", "1.5", "2"),
    pytest.param("kwd", "1.225", "1.225"),
    pytest.param("usd", "1.225", "1.23"),
    ("usd", "1.25", "1.25"),
])
def test_inventory_valuation_currency_and_half_up(monkeypatch, currency, raw, expected):
    class Products:
        def select_related(self, *args):
            return self

        def order_by(self, *args):
            return [NS(category_id=None, name="Material", cost_currency=currency,
                       unit_cost=Decimal(raw), total_quantity=1)]
    monkeypatch.setattr(reports_completeness_inventory, "_products", lambda makerspace_id: Products())
    result = reports_completeness_inventory.build_inventory_valuation(1)
    assert [(row["currency"], row["stock_value"]) for row in result.records] == [(currency, Decimal(expected))]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "CENSUS-D05-3: backend/apps/operations/reports_machine_consumables.py:17; "
    "snapshot/group/expose usage currency and use shared ISO HALF_UP rounding"))
def test_consumable_valuation_report_declares_its_currency():
    assert "currency" in reports_machine_consumables.FIELDS


@pytest.mark.django_db
def test_event_finance_keeps_each_currency_on_a_separate_row(money_world, monkeypatch):
    w = money_world
    event = w.subjects["events"][1].event
    at = datetime(2026, 1, 2, tzinfo=timezone.utc)
    rows = [MoneyRow(at=at, column="income", domain="events", currency=currency,
                    amount=Decimal(value), event_id=event.pk)
            for currency, value in [("usd", 1), ("kwd", 2), ("jpy", 300)]]
    monkeypatch.setattr(finance, "money_rows", lambda space, date_range, payer_ids: iter(rows))
    result = finance.event_finance(w.space, event_id=event.pk)
    assert [(row["event_id"], row["currency"], row["income"], row["net"]) for row in result] == [
        (event.pk, "jpy", Decimal(300), Decimal(300)), (event.pk, "kwd", Decimal(2), Decimal(2)),
        (event.pk, "usd", Decimal(1), Decimal(1))]
