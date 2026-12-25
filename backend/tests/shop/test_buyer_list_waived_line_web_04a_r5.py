"""line-web-04a-r5 F2: the buyer's order list carries the payment's status, so `payment_waived` asks the database
nothing per order. DB-free."""

from types import SimpleNamespace
from unittest import mock

from apps.shop.serializers_public import ShopBuyerOrderSerializer


def test_an_annotated_order_needs_no_payment_lookup():
    serializer = ShopBuyerOrderSerializer()
    with mock.patch("apps.shop.orders_core.order_payment") as lookup:
        assert serializer.get_payment_waived(SimpleNamespace(paid_at="x", payment_status_for_list="waived")) is True
        assert serializer.get_payment_waived(SimpleNamespace(paid_at="x", payment_status_for_list="paid_online")) is False
        assert serializer.get_payment_waived(SimpleNamespace(paid_at="x", payment_status_for_list=None)) is False
    lookup.assert_not_called()
