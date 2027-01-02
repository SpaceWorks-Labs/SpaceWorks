"""Tax, frozen shop figures and credit-note allocation share exact currency arithmetic."""
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from apps.payments import tax_preview
from apps.payments.tax import snapshot
from apps.payments.tax.apportion import apportion_figures
from apps.payments.tax.engine import largest_remainder, q, tax_on
from apps.payments.tax.models_tax import MakerspaceTaxSettings
from apps.shop import tax_lines

pytestmark = pytest.mark.area_payments_ledger


@pytest.mark.parametrize("currency,expected,gross", [
    ("usd", "0.50", "10.50"), ("kwd", "0.50", "10.50"), ("jpy", "1", "11"),
])
def test_exclusive_tax_preserves_taxable_plus_tax(currency, expected, gross):
    assert tax_on(Decimal("10"), 500, inclusive=False, currency=currency) == (
        Decimal("10"), Decimal(expected), Decimal(gross))
    assert tax_on(Decimal(0), 500, inclusive=False, currency=currency) == (Decimal(0),) * 3


@pytest.mark.parametrize("currency,expected", [("usd", ["0.34", "0.33", "0.33"]),
    ("kwd", ["0.34", "0.33", "0.33"]), ("jpy", ["1", "0", "0"])])
def test_largest_remainder_never_creates_or_loses_minor_units(currency, expected):
    shares = largest_remainder(Decimal(1), [1, 1, 1], currency)
    assert shares == [Decimal(value) for value in expected]
    assert sum(shares) == Decimal(1)
    assert largest_remainder(0, [1, 1, 1], currency) == [Decimal(0)] * 3


@pytest.mark.parametrize("currency,taxable,tax", [("usd", "3.60", "0.40"),
    ("kwd", "3.60", "0.40"), ("jpy", "4", "0")])
def test_partial_full_and_zero_credit_note_figures(currency, taxable, tax):
    figures = {"gross": "10", "taxable": "9", "tax": "1", "components": [
        {"code": "tax", "label": "Tax", "rate_bps": 1000, "amount": "1"}]}
    partial = apportion_figures(figures, Decimal(4), currency)
    assert (partial.taxable, partial.tax, partial.gross) == (Decimal(taxable), Decimal(tax), Decimal(4))
    assert partial.taxable + sum(part.amount for part in partial.components) == Decimal(4)
    full = apportion_figures(figures, Decimal(10), currency)
    assert (full.taxable, full.tax, full.gross) == (Decimal(9), Decimal(1), Decimal(10))
    zero = apportion_figures(figures, Decimal(0), currency)
    assert (zero.taxable, zero.tax, zero.gross) == (Decimal(0),) * 3


@pytest.mark.parametrize("currency,rounded,gross", [("usd", "10.00", "10.50"),
    ("kwd", "10.00", "10.50"), ("jpy", "10", "11")])
def test_charge_freezes_the_computed_figures_without_repricing(monkeypatch, currency, rounded, gross):
    policy = MakerspaceTaxSettings(mode="single", tax_name="Tax", rate_bps=500, prices_include_tax=False)
    prepared = snapshot.snapshot_for(policy, currency=currency)
    monkeypatch.setattr(snapshot, "build_snapshot", lambda *args, **kwargs: dict(prepared))
    amount, frozen = snapshot.freeze_for_charge(object(), Decimal("9.995"), currency)
    assert amount == Decimal(gross)
    assert (frozen["currency"], Decimal(frozen["entered_amount"])) == (currency, Decimal(rounded))
    assert tuple(Decimal(frozen["figures"][key]) for key in ("taxable", "tax", "gross")) == (
        Decimal(rounded), Decimal(gross) - Decimal(rounded), Decimal(gross))
    zero, empty = snapshot.freeze_for_charge(object(), Decimal(0), currency)
    assert zero == Decimal(0)
    assert tuple(Decimal(empty["figures"][key]) for key in ("taxable", "tax", "gross")) == (Decimal(0),) * 3


@pytest.mark.parametrize("currency,taxable,tax", [("usd", "9.52", "0.48"),
    ("kwd", "9.52", "0.48"), ("jpy", "10", "0")])
def test_shop_line_tax_and_frozen_charge_totals_agree(monkeypatch, currency, taxable, tax):
    policy = MakerspaceTaxSettings(mode="single", tax_name="Tax", rate_bps=500, prices_include_tax=True)
    # Supply stored policy data only; real tax, snapshot and allocation code all execute.
    monkeypatch.setattr(tax_lines, "_policy", lambda space: policy)
    variant = NS(product=NS(tax_rate_bps=500, hsn_code="D05"))
    quote = NS(currency=currency, lines=[NS(net=Decimal("10"))])
    rows = tax_lines.line_taxes(object(), [(variant, 1)], quote)
    assert rows == [{"rate_bps": 500, "hsn_code": "D05", "taxable": Decimal(taxable),
                     "tax": Decimal(tax), "gross": Decimal("10")}]
    amount, frozen = tax_lines.frozen_tax(object(), rows, Decimal("10"), currency)
    assert (amount, frozen["currency"], frozen["source"]) == (Decimal("10"), currency, "shop_tax_classes")
    assert tuple(Decimal(frozen["figures"][key]) for key in ("taxable", "tax", "gross")) == (
        Decimal(taxable), Decimal(tax), Decimal("10"))
    assert sum(Decimal(part["amount"]) for part in frozen["figures"]["components"]) == Decimal(tax)


@pytest.mark.parametrize("currency,expected", [("usd", "1.24"), ("kwd", "1.24"), ("jpy", "1")])
def test_no_tax_preview_still_obeys_the_currency_grid(currency, expected):
    policy = MakerspaceTaxSettings(mode="none")
    result = tax_preview.preview(object(), policy, {"currency": currency, "amount": Decimal("1.235")})
    assert (result["currency"], result["entered_amount"], result["taxable"], result["tax"], result["gross"]) == (
        currency, Decimal(expected), Decimal(expected), Decimal(0), Decimal(expected))
    assert q("1.235", currency) == Decimal(expected)
