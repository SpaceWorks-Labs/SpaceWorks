"""line-web-04a-r4 F2: the staff order and the receipt carry the space's zone, so the desk reads the hold and the
receipt date on the space's clock, as the PDF does. Database-free: the order is a stand-in."""

from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from apps.shop import receipts
from apps.shop.serializers_staff import ShopReceiptSerializer, ShopStaffOrderSerializer

ZONE = "Pacific/Chatham"


def test_the_staff_order_carries_the_space_zone():
    field = ShopStaffOrderSerializer().fields["space_timezone"]
    assert field.read_only
    assert field.get_attribute(SimpleNamespace(makerspace=SimpleNamespace(timezone=ZONE))) == ZONE


def test_the_receipt_carries_the_space_zone():
    order = SimpleNamespace(pk=1, makerspace=SimpleNamespace(name="Lab", timezone=ZONE), guest_name="", is_guest=False,
                            pickup_code="K7", channel="online", currency="inr", lines=SimpleNamespace(all=lambda: []),
                            subtotal=Decimal("5"), discount_total=Decimal("0"), tax_total=Decimal("0"),
                            total=Decimal("5"), amount_due=Decimal("5"), status="paid", paid_at=None)
    with mock.patch.object(receipts, "order_payment", return_value=None), \
            mock.patch.object(receipts, "_document", return_value=None), \
            mock.patch.object(receipts, "feature_enabled", return_value=False):
        payload = receipts.receipt_payload(order)
    assert payload["space_timezone"] == ZONE
    assert "space_timezone" in ShopReceiptSerializer().fields
