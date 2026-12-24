"""line-web-04a-r2 F5: a pickup event carries its own zone, so the checkout shows the event's time. Database-free."""

from datetime import datetime, timezone as dt_timezone

from apps.shop.serializers_public import ShopPickupEventSerializer


def test_the_pickup_event_carries_its_zone():
    row = {"id": 4, "title": "Maker Fair", "starts_at": datetime(2026, 10, 17, 18, 0, tzinfo=dt_timezone.utc),
           "timezone_name": "Asia/Kolkata"}
    assert ShopPickupEventSerializer(row).data["timezone_name"] == "Asia/Kolkata"


def test_an_older_row_without_a_zone_still_serializes():
    row = {"id": 4, "title": "Maker Fair", "starts_at": datetime(2026, 10, 17, 18, 0, tzinfo=dt_timezone.utc)}
    assert "timezone_name" not in ShopPickupEventSerializer(row).data
