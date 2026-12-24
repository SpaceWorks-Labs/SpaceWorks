"""line-web-04a-r4 F3: a waived shop charge took no money, so the receipt never says it was paid by "unclaimed", and the
buyer's order says it was waived. Database-free: the order and payment are stand-ins."""

from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from apps.shop import receipts
from apps.shop.serializers_public import ShopBuyerOrderSerializer


def _order():
    return SimpleNamespace(pk=1, makerspace=SimpleNamespace(name="Lab", timezone="Asia/Kolkata"), guest_name="", is_guest=False,
                           pickup_code="K7", channel="online", currency="inr", lines=SimpleNamespace(all=lambda: []),
                           subtotal=Decimal("500"), discount_total=Decimal("0"), tax_total=Decimal("0"), total=Decimal("500"),
                           amount_due=Decimal("500"), status="paid", paid_at=None)


def _payload(payment):
    with mock.patch.object(receipts, "order_payment", return_value=payment), \
            mock.patch.object(receipts, "_document", return_value=None), \
            mock.patch.object(receipts, "feature_enabled", return_value=False):
        return receipts.receipt_payload(_order())


def test_a_waived_charge_is_marked_waived_with_no_method():
    payload = _payload(SimpleNamespace(status="waived", provider="unclaimed"))
    assert payload["waived"] is True
    assert payload["method"] == ""


def test_an_online_payment_without_a_document_reads_online_not_the_provider():
    payload = _payload(SimpleNamespace(status="paid_online", provider="razorpay"))
    assert (payload["waived"], payload["method"]) == (False, "online")


def test_the_buyer_order_says_it_was_waived():
    serializer = ShopBuyerOrderSerializer()
    order = SimpleNamespace(paid_at="2026-12-19T12:30:00Z")
    with mock.patch("apps.shop.orders_core.order_payment", return_value=SimpleNamespace(status="waived")):
        assert serializer.get_payment_waived(order) is True
    assert serializer.get_payment_waived(SimpleNamespace(paid_at=None)) is False
