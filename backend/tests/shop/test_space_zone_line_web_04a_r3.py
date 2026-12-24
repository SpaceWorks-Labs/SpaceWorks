"""line-web-04a-r3 F4: the shop summary and a buyer's order carry the space's zone. Database-free."""

from types import SimpleNamespace

from apps.shop.serializers_public import ShopBuyerOrderSerializer, ShopSummarySerializer


def test_the_summary_carries_the_space_zone():
    data = {"name": "Lab", "currency": "inr", "pay_online": False, "guest_checkout": True, "member_prices": False,
            "policy_text": "", "pickup_note": "", "returns_days": 0, "hold_minutes": None, "pickup_events": [],
            "timezone": "Asia/Kolkata"}
    assert ShopSummarySerializer(data).data["timezone"] == "Asia/Kolkata"


def test_the_buyer_order_names_the_space_zone():
    field = ShopBuyerOrderSerializer().fields["space_timezone"]
    assert field.to_representation(field.get_attribute(SimpleNamespace(makerspace=SimpleNamespace(timezone="Asia/Kolkata")))) == "Asia/Kolkata"
