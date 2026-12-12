"""Every registered price component executes its real builder, without a database."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from apps.payments.money import to_provider_minor_units
from apps.payments.pricing.build_loans import accountability_suggestion
from apps.payments.pricing.components import DOMAINS
from apps.payments.pricing.quotes import Quote
from apps.payments.pricing.rates import Rate
from apps.payments.pricing.resolver import quote

pytestmark = pytest.mark.area_payments_ledger
CASES = {
    ("loans", "rental_per_loan"): "rental",
    ("loans", "rental_per_day"): "rental",
    ("loans", "deposit"): "deposit",
    ("loans", "late_per_day"): "late",
    ("loans", "damage"): "damaged",
    ("loans", "lost"): "missing",
    ("machines", "time"): "machine",
    ("machines", "material"): "machine",
    ("machines", "per_job"): "machine",
    ("bookings", "per_booking"): "booking",
    ("bookings", "per_hour"): "booking",
    ("events", "per_registration"): "event",
    ("events", "venue_fee"): "venue",
    ("events", "venue_fee_per_hour"): "venue",
    ("membership", "dues"): "plan",
    ("membership", "joining_fee"): "joining",
    ("shop", "item"): "shop",
}
COMPONENTS = {(str(domain), item.key): item for domain, items in DOMAINS.items() for item in items}
CURRENCIES = ("usd", "kwd", "jpy")
ROUNDED = {
    "usd": {"0": "0.00", "1.235": "1.24", "9.995": "10.00"},
    "kwd": {"0": "0.00", "1.235": "1.24", "9.995": "10.00"},
    "jpy": {"0": "0", "1.235": "1", "9.995": "10"},
}


class Card:
    """Only stored rates are supplied; all arithmetic remains in product builders."""
    mode = "paid"
    failed_job_charge = "full"

    def __init__(self, currency, component, amount):
        self.currency, self.component, self.amount = currency, component, Decimal(amount)
        self.payment_settings = NS(loan_deposit_mode="fixed")
        # late_lines counts grace and late days in the space zone (build_loans.late_lines -> local_time); UTC keeps the census clock.
        self.makerspace = NS(timezone="UTC")

    def resolve(self, key, *args, **kwargs):
        return Rate(amount=self.amount if key == self.component else Decimal(0), source="default")

    def default(self, key):
        return self.resolve(key)

    def prefetch(self, *args):
        pass


def built(domain, component, currency, raw):
    amount = Decimal(raw)
    card = Card(currency, component, raw)
    kind = CASES[domain, component]
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    item = NS(pk=1, name="Item", deposit_amount=0, unit_cost=0)
    params, target = {}, None
    if domain == "loans":
        if kind in {"damaged", "missing"}:
            value, source = accountability_suggestion(card, item, 1, kind)
            return value, currency, (), source
        params = {"items": [(item, 1)], "days": 1, "components": [kind],
                  "due_at": now - timedelta(days=1), "now": now}
    elif domain == "machines":
        params = {"minutes": 60, "quantity": 1}
    elif domain == "bookings":
        target = NS(pk=1, name="Room", payment_amount=0)
        params = {"starts_at": now, "ends_at": now + timedelta(hours=1)}
    elif domain == "events":
        target = NS(pk=1, title="Event", payment_amount=amount,
                    starts_at=now, ends_at=now + timedelta(hours=1))
        if kind == "venue":
            params = {"venue_fee": NS(mode="custom", amount=amount, room_id=None,
                                      basis="per_hour" if component.endswith("per_hour") else "flat")}
    elif domain == "membership":
        target = NS(pk=1, name="Plan", amount=amount) if kind == "plan" else None
        params = {"joining": kind == "joining"}
    elif domain == "shop":
        target = None
        variant = NS(pk=1, name="Standard", price=amount, sku="D05", product_id=1,
                     product=NS(name="Tool"))
        params = {"lines": [(variant, 1)]}
    result = quote(None, domain, target=target, params=params, card=card, discounts=False)
    return result.total, result.currency, result.lines, result


def test_every_registered_component_has_a_behavior_case():
    assert set(COMPONENTS) == set(CASES)


@pytest.mark.parametrize("operation", sorted(COMPONENTS), ids=lambda pair: ".".join(pair))
@pytest.mark.parametrize("currency", CURRENCIES)
@pytest.mark.parametrize("raw", ("0", "1.235", "9.995"))
def test_every_component_zero_rounding_and_currency(operation, currency, raw):
    domain, component = operation
    total, actual_currency, lines, result = built(domain, component, currency, raw)
    assert (total, actual_currency) == (Decimal(ROUNDED[currency][raw]), currency)
    assert isinstance(total, Decimal)
    assert to_provider_minor_units(total, currency) == int(
        Decimal(ROUNDED[currency][raw]) * {"usd": 100, "kwd": 1000, "jpy": 1}[currency])
    if raw != "0" and component not in {"damage", "lost"}:
        assert [(entry.component, entry.subject_type, entry.quantity, entry.gross, entry.net)
                for entry in lines] == [(component, COMPONENTS[operation].subject_type, Decimal(1), total, total)]
    if isinstance(result, Quote):
        snapshot = result.to_snapshot()
        assert (snapshot["currency"], Decimal(snapshot["total"])) == (currency, total)
        assert sum((entry.net for entry in lines), Decimal(0)) == total
