"""The real basket -> order/lines -> one ledger charge path, including zero."""
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.payments.models import MakerspacePaymentSettings, Payment
from apps.shop.models import ShopOrder, ShopOrderLine
from apps.shop.orders_core import create_order, raise_charge
from apps.shop.pricing import priced_basket
from tests.census.test_ledger_census_D05 import money_world as money_world
from tests.shop.helpers import product

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]


@pytest.fixture
def shop_world(money_world):
    from apps.makerspaces.module_install import install_module
    w = money_world
    install_module(w.space, "shop")
    w.space.refresh_from_db()
    w.space.enabled_features = sorted(set(w.space.enabled_features) | {"charges.shop"})
    w.space.save(update_fields=["enabled_features"])
    _, w.variant = product(w.space, w.actor, name="Census shop item", stock=10)
    return w


@pytest.mark.parametrize("currency,raw,expected", [("usd", "1.235", "1.24"),
    ("kwd", "1.235", "1.24"), ("jpy", "9.500", "10"),
    ("usd", "0", "0"), ("kwd", "0", "0"), ("jpy", "0", "0")])
def test_basket_order_line_and_charge_agree_exactly(shop_world, currency, raw, expected):
    w = shop_world
    settings = MakerspacePaymentSettings.for_makerspace(w.space)
    settings.default_currency = currency
    settings.save()
    w.variant.price = Decimal(raw)
    w.variant.save(update_fields=["price"])
    buyer = w.subjects["shop"][2]
    basket = priced_basket(w.space, [{"variant_id": w.variant.pk, "quantity": 1}], person=buyer)
    assert (basket.quote.currency, basket.quote.total) == (currency, Decimal(expected))
    before = AuditLog.objects.count()
    order = create_order(w.space, basket, channel="online", status="awaiting_payment", actor=w.actor, buyer=buyer)
    payment = raise_charge(order, basket, actor=w.actor)
    order.refresh_from_db()
    row = ShopOrderLine.objects.get(order=order)
    assert (order.currency, order.total, order.amount_due, row.unit_amount, row.line_total) == (
        currency, Decimal(expected), Decimal(expected), Decimal(expected), Decimal(expected))
    assert order.pricing_snapshot == basket.quote.to_snapshot(bundles=basket.bundles)
    if Decimal(expected):
        assert (payment.amount, payment.currency, payment.provider, payment.pricing_snapshot) == (
            Decimal(expected), currency, "unclaimed", basket.quote.to_snapshot())
        assert Payment.objects.filter(makerspace=w.space).count() == 1
        expected_audit = ["payment.created", "payment.document_issued"]
    else:
        assert payment is None
        assert Payment.objects.filter(makerspace=w.space).count() == 0
        expected_audit = ["charge.free_by_pricing"]
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[before:]) == expected_audit


def test_cash_session_never_adds_foreign_currency_receipts(shop_world):
    from django.utils import timezone
    from apps.payments.reconciliation import mark_offline
    from apps.payments.services import create_payment
    from apps.shop.services_cash import expected_cash, open_cash
    w = shop_world
    settings = MakerspacePaymentSettings.for_makerspace(w.space)
    settings.default_currency = "usd"
    settings.save()
    session = open_cash(w.space, actor=w.actor, opening_float=Decimal(10))
    # ShopOrder.save forbids repricing: seed the foreign quote at INSERT instead.
    order = ShopOrder.objects.create(makerspace=w.space, buyer=w.subjects["shop"][2], created_by=w.actor,
        status="awaiting_payment", pickup_code="D05-FOREIGN", cash_session=session,
        currency="jpy", subtotal=Decimal(100), total=Decimal(100), amount_due=Decimal(100))
    payment = create_payment(makerspace=w.space, subject_type="shop_order", subject_id=order.pk,
        member=order.buyer, amount=Decimal(100), currency="jpy", created_by=w.actor)
    mark_offline(payment, w.actor, {"method": "cash", "reference": "JPY receipt", "received_at": timezone.now()})
    assert session.currency == "usd"
    assert expected_cash(session) == (Decimal(10), Decimal(0), Decimal(0))
