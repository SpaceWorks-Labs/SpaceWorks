"""Money functions execute with literal currency expectations, not self-derived oracles."""
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from apps.events import orders_codes, orders_refunds, programme_charges
from apps.machines import sessions_billing
from apps.payments import capture_flags, checkout_coordination, services_mobile, services_refunds, unbooked_money
from apps.payments.checkout_provider import _application_fee_amount
from apps.payments.exceptions_refunds import RefundCaseConflict, RefundNotAllowed
from apps.payments.money import AmountNotCapturable, quantize_money, to_minor_units, to_provider_minor_units
from apps.payments.pricing.build_machines import consumable_lines
from apps.payments.pricing.discounts import apply, savings
from apps.payments.pricing.quotes import money
from apps.payments.refund_policy import round_down
from apps.payments.services_refund_decisions import _amount
from apps.shop.services_returns import _share
from tests.census.test_components_census_D05 import Card, built

pytestmark = pytest.mark.area_payments_ledger
GRID = [("usd", "1.24", 124, "1.23"), ("kwd", "1.24", 1240, "1.23"), ("jpy", "1", 1, "1")]


@pytest.mark.parametrize("currency,rounded,minor,floored", GRID)
def test_rounding_helpers_and_every_provider_minor_wrapper(currency, rounded, minor, floored):
    expected = Decimal(rounded)
    assert quantize_money("1.235", currency) == expected
    assert money("1.235", currency) == expected
    assert round_down("1.235", currency) == Decimal(floored)
    payment = NS(amount=expected, currency=currency)
    for operation in (checkout_coordination._stripe_minor, services_mobile._minor, services_refunds._minor):
        assert operation(payment) == minor
    assert to_minor_units(expected, currency) == minor
    assert to_provider_minor_units(expected, currency) == minor
    assert quantize_money(0, currency) == Decimal(0)
    assert to_provider_minor_units(0, currency) == 0


@pytest.mark.parametrize("currency,raw", [("usd", "0.001"), ("kwd", "0.255"), ("jpy", "0.5")])
def test_provider_refuses_subminor_amount_instead_of_rounding(currency, raw):
    with pytest.raises(AmountNotCapturable) as refused:
        to_provider_minor_units(Decimal(raw), currency)
    assert str(refused.value) == "amount_not_capturable"


@pytest.mark.parametrize("currency,fee", [("usd", 25), ("kwd", 250), ("jpy", 0)])
def test_platform_fee_in_provider_units(currency, fee):
    assert _application_fee_amount(Decimal("10"), 250, currency) == fee
    assert _application_fee_amount(Decimal("0"), 250, currency) == 0


@pytest.mark.parametrize("currency,rounded,minor,floored", GRID)
def test_consumable_profile_session_and_programme_snapshots(currency, rounded, minor, floored):
    card = Card(currency, "consumable", "1.235")
    rows = consumable_lines(card, [{"name": "Material", "kind": "material", "quantity": 1,
        "unit_price": Decimal("1.235"), "definition_id": 1, "key": "mat", "unit": "g"}])
    assert [(row.component, row.gross, row.net) for row in rows] == [("consumable", Decimal(rounded), Decimal(rounded))]
    snapshot = {"currency": currency, "mode": "paid", "lines": [{"component": "time",
                "unit_amount": "1.235", "source": "default", "detail": {}}]}
    result = sessions_billing.final_quote(snapshot, 60)
    assert (result.currency, result.total) == (currency, Decimal(rounded))
    assert sessions_billing.final_quote(snapshot, 0).total == Decimal(0)
    for subject in ("submission_fee", "event_deposit", "team_registration"):
        frozen = programme_charges._snapshot(NS(), subject, Decimal("1.235"), currency, {"id": 1})
        assert (frozen["currency"], Decimal(frozen["total"])) == (currency, Decimal(rounded))
        assert [row["subject_type"] for row in frozen["lines"]] == [subject]


@pytest.mark.parametrize("currency,expected", [("usd", "2.50"), ("kwd", "2.50"), ("jpy", "3")])
def test_discounts_and_event_promo_use_the_quote_currency(currency, expected):
    amount = Decimal("10")
    rule = NS(components=("per_registration",), percent_bps=2500, amount_off=Decimal(0))
    lines = [NS(component="per_registration", net=amount)]
    assert savings(rule, "events", lines, currency) == {0: Decimal(expected)}
    assert savings(rule, "events", [NS(component="per_registration", net=Decimal(0))], currency) == {}
    original = built("events", "per_registration", currency, "10")[3]
    rule.pk, rule.name, rule.audience = 1, "Discount", "all_members"
    discounted = apply(original, rule, {0: Decimal(expected)})
    assert (discounted.currency, discounted.total, discounted.discount_total) == (
        currency, Decimal(10) - Decimal(expected), Decimal(expected))
    promo = NS(percent_off=25, amount_off=Decimal(0), applies_per="order", ticket_type_id=None, max_uses=5, uses=0)
    assert orders_codes._off(promo, amount, currency) == Decimal(expected)
    discounts, uses = orders_codes.apply_promo(promo, [(0, NS(pk=1), 1, amount)], currency)
    assert (discounts, uses) == ({0: Decimal(expected)}, 1)
    assert orders_codes.apply_promo(promo, [(0, NS(pk=1), 1, Decimal(0))], currency) == ({}, 0)
    assert orders_codes._off(promo, Decimal(0), currency) == Decimal(0)


@pytest.mark.parametrize("currency,share", [("usd", "3.33"), ("kwd", "3.33"), ("jpy", "3")])
def test_event_seat_and_shop_unit_refund_shares_floor_without_overpaying(currency, share):
    # The final unit takes the balance left by earlier refunded or pending units.
    row = NS(line_total=Decimal("10"), quantity=3, seats_per_unit=1, order=NS(currency=currency),
             returned_amount=Decimal(0))  # the query sums what earlier returns took
    assert orders_refunds.seat_share(NS(line=row)) == Decimal(share)
    first = _share(row, 1, row.line_total)
    assert first == Decimal(share)
    assert _share(row, 3, row.line_total) == Decimal("10")
    last = _share(row, 1, row.line_total, already=2, pending_amount=first * 2)
    assert first * 2 + last == row.line_total
    row.line_total = Decimal(0)
    assert orders_refunds.seat_share(NS(line=row)) == _share(row, 1, row.line_total) == Decimal(0)


@pytest.mark.parametrize("currency", ("usd", "kwd", "jpy"))
@pytest.mark.parametrize("raw", ("4", "10"))
def test_refund_case_partial_and_full_amounts(currency, raw):
    result = _amount(raw, NS(due_amount=Decimal("10")), NS(currency=currency), Decimal("10"))
    assert result == Decimal(raw)


@pytest.mark.parametrize("currency,raw,status,code", [
    ("usd", "0", 400, "refund_amount_invalid"), ("kwd", "0.255", 400, "refund_amount_invalid"),
    ("jpy", "0.5", 400, "refund_amount_invalid"), ("usd", "11", 409, "refund_exceeds_balance"),
    ("kwd", "11", 409, "refund_exceeds_balance"), ("jpy", "11", 409, "refund_exceeds_balance"),
])
def test_refund_case_zero_subminor_and_over_refund_are_exactly_refused(currency, raw, status, code):
    with pytest.raises((RefundNotAllowed, RefundCaseConflict)) as refused:
        _amount(raw, NS(due_amount=Decimal("10")), NS(currency=currency), Decimal("10"))
    assert (refused.value.status_code, refused.value.detail["code"]) == (status, code)


@pytest.mark.parametrize("currency,minor", [("usd", 1000), ("kwd", 10000), ("jpy", 10)])
def test_capture_amount_never_uses_a_different_currency(currency, minor):
    payment = NS(amount=Decimal(10), currency=currency)
    assert capture_flags.captured_amount(minor, currency, payment) == Decimal(10)
    assert capture_flags.differs(payment, minor, currency) is False
    other = "jpy" if currency != "jpy" else "kwd"
    assert capture_flags.captured_amount(minor, other, payment) is None
    assert capture_flags.differs(payment, minor, other) is True
    assert capture_flags.captured_amount(0, currency, payment) is None


@pytest.mark.parametrize("currency,minor,shown", [
    ("usd", 124, "1.24 USD"), ("kwd", 1240, "1.240 KWD"), ("jpy", 1, "1 JPY"), ("usd", 0, "0.00 USD")])
@pytest.mark.parametrize("kind,word", [("paid", "a payment"), ("refunded", "a refund"), ("disputed", "a dispute")])
def test_unbooked_money_is_named_in_the_units_of_its_currency(currency, minor, shown, kind, word):
    money = NS(kind=kind, amount_minor=minor, currency=currency, provider="stripe", reference="re_1")
    assert f"reports {word} of {shown} (reference re_1)" in unbooked_money._sentence(money)
