"""line-web-04a P3-F7: the shop summary lists every public category for the filter chips.

The web built the chips from whichever product pages it had read, so a category whose products sit on
page 2+ had no chip. The first test is database-free; the second needs PostgreSQL.
"""

import pytest

from apps.shop.serializers_public import ShopSummarySerializer


def test_the_summary_serializer_carries_the_category_list():
    data = {"name": "Lab", "currency": "inr", "pay_online": False, "guest_checkout": True, "member_prices": False,
            "policy_text": "", "pickup_note": "", "returns_days": 0, "hold_minutes": None, "pickup_events": [],
            "categories": ["Stationery", "Zines"]}
    assert ShopSummarySerializer(data).data["categories"] == ["Stationery", "Zines"]


@pytest.mark.django_db
def test_the_summary_lists_categories_of_public_products_only():
    from apps.shop.public import shop_summary
    from tests.shop.helpers import manager, product, shop_space

    space = shop_space("cats-04a")
    staff = manager(space)
    for index in range(30):
        product(space, staff, name=f"Pen {index}", category="Stationery", stock=0)
    product(space, staff, name="Zine", category="Zines", stock=0)
    product(space, staff, name="Plain", stock=0)
    product(space, staff, name="Hidden", category="Secret", is_public=False, stock=0)

    assert shop_summary(space)["categories"] == ["Stationery", "Zines"]
