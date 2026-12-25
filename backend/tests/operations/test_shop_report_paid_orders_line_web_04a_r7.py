"""line-web-04a-r7 F2 on PostgreSQL. `paid_orders` reads each order's charge status in a subquery: a waived order
counts as an order but takes no money, and a free order (no charge) counts as before. An order paid twice whose
second payment is refunded keeps its sales: the shop still holds that money, so the net is 500, not 0."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.operations.reports_shop import paid_orders, shop_summary
from apps.payments.models import MakerspacePaymentSettings, Payment, PaymentCaptureFlag, Refund
from apps.payments.reconciliation import mark_offline, waive
from apps.payments.refund_policy import capture_payment_key
from apps.payments.services import create_payment
from apps.shop.models import ShopOrder
from tests.census.test_ledger_census_D05 import money_world as money_world
from tests.census.test_shop_census_D05 import shop_world as shop_world

pytestmark = [pytest.mark.django_db]


def _order(w, code, amount, *, charge=None):
    MakerspacePaymentSettings.objects.update_or_create(makerspace=w.space, defaults={"default_currency": "usd"})
    order = ShopOrder.objects.create(makerspace=w.space, buyer=w.subjects["shop"][2], created_by=w.actor, status="paid",
        pickup_code=code, currency="usd", subtotal=Decimal(amount), total=Decimal(amount), amount_due=Decimal(amount),
        paid_at=timezone.now() - timedelta(minutes=5))
    if charge is None:
        return order, None
    payment = create_payment(makerspace=w.space, subject_type="shop_order", subject_id=order.pk,
        member=order.buyer, amount=Decimal(amount), currency="usd", created_by=w.actor)
    if charge == "waived":
        waive(payment, w.actor)
    else:
        mark_offline(payment, w.actor, {"method": "cash", "reference": code, "received_at": timezone.now()})
    return order, payment


def test_paid_orders_tells_a_waived_a_paid_and_a_free_order_apart(shop_world):
    w = shop_world
    waived, _ = _order(w, "R7-WAIVED", "500", charge="waived")
    paid, _ = _order(w, "R7-PAID", "200", charge="paid")
    free, _ = _order(w, "R7-FREE", "0")
    statuses = {order.pk: order.report_payment_status for order in paid_orders(w.space, None)}
    assert statuses == {waived.pk: "waived", paid.pk: "paid_offline", free.pk: None}
    totals = shop_summary(w.space)["by_currency"][0]["totals"]
    assert (totals["orders"], totals["sales"], totals["net"]) == (3, Decimal("200"), Decimal("200"))


def test_a_refunded_second_payment_leaves_the_net_alone(shop_world):
    """Built as `tests/payments/test_line_money_02_refund_events.py` builds a separate capture: `Refund.clean` only
    accepts a capture key that names a duplicate flagged for a refund case, on the charge's own provider."""
    w = shop_world
    order, _ = _order(w, "R7-TWICE", "500")
    payment = Payment.objects.create(makerspace=w.space, subject_type=Payment.SubjectType.SHOP_ORDER, subject_id=order.pk,
        member=order.buyer, amount=Decimal("500"), currency="usd", created_by=w.actor, subject_label="Shop order")
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.PAID_ONLINE, stripe_payment_intent_id="pi_r7_first")
    PaymentCaptureFlag.objects.create(
        makerspace=w.space, payment=payment, kind=PaymentCaptureFlag.Kind.DUPLICATE, provider=Payment.Provider.STRIPE,
        provider_payment_id="pi_r7_second", captured_minor=50000, captured_currency="usd", captured_amount=Decimal("500"),
        prior_status=Payment.Status.PAID_ONLINE, resolution=PaymentCaptureFlag.Resolution.REFUND_CASE,
        resolved_at=timezone.now(), resolved_by=w.actor)
    Refund.objects.create(payment=payment, amount=Decimal("500"), currency="usd", status=Refund.Status.SUCCEEDED,
        provider=Refund.Provider.STRIPE, capture_payment_key=capture_payment_key("pi_r7_second"), created_by=w.actor,
        settled_at=timezone.now())
    totals = shop_summary(w.space)["by_currency"][0]["totals"]
    assert (totals["sales"], totals["refunds"], totals["net"]) == (Decimal("500"), Decimal("0"), Decimal("500"))
