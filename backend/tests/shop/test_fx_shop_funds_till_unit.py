"""persona-fx-shop-funds F2 and F4 without a database."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from apps.inventory import availability_shop
from apps.shop.models_pos import ShopCashSession


def test_only_an_open_drawer_has_to_be_the_only_one():
    constraint = next(c for c in ShopCashSession._meta.constraints if c.name == "shop_cash_session_one_open")
    assert constraint.condition.children == [("status", "open")]


def test_a_shelf_count_is_measured_against_the_record_under_its_lock():
    locked = SimpleNamespace(pk=1, linked_product_id=None, on_hand=10, held=0, save=MagicMock())
    movement = SimpleNamespace(ADJUST_KINDS=("count",))
    with patch.object(availability_shop, "_models", return_value=(None, None, movement)), \
            patch.object(availability_shop, "_locked_variants", return_value={1: locked}), \
            patch.object(availability_shop, "_record") as record, patch.object(availability_shop, "_after_drop"):
        # The counter saw 12 listed; 2 sold meanwhile; 10 are on the shelf and 10 is what stays.
        availability_shop.adjust.__wrapped__(SimpleNamespace(pk=1), -2, kind="count", actor=None,
                                             reason="Counted", counted=10)
    assert locked.on_hand == 10
    record.assert_not_called()
