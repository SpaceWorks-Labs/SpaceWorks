from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.events.orders_codes import apply_promo
from apps.events.orders_errors import OrderRefused
from apps.events.orders_quote import _addons


def test_order_promo_rounding_never_overallocates_the_discount():
    promo = SimpleNamespace(ticket_type_id=None, applies_per="order", percent_off=0, amount_off=Decimal("0.02"))
    tickets = [(index, SimpleNamespace(pk=index), 1, Decimal("1.00")) for index in range(4)]

    discounts, uses = apply_promo(promo, tickets, "usd")

    assert uses == 1
    assert sum(discounts.values()) == Decimal("0.02")
    assert min(discounts.values()) == Decimal("0.00")


@pytest.mark.parametrize(
    ("variants", "stock", "limit", "status", "code"),
    [
        ((2, 2), 1, 0, 409, "sold_out"),
        ((2, 3), 10, 1, 400, "order_limit"),
    ],
)
def test_addon_basket_checks_total_quantities(variants, stock, limit, status, code):
    addon = SimpleNamespace(pk=1, per_order_limit=limit, is_active=True)

    def find_variant(*, pk, addon):
        return SimpleNamespace(first=lambda: SimpleNamespace(pk=pk, addon_id=addon.pk, is_active=True))

    items = [{"addon_id": addon.pk, "variant_id": variant, "quantity": 1} for variant in variants]
    with (
        patch("apps.events.feature_gates.require_feature"),
        patch("apps.events.models.EventAddon.objects.filter", return_value=SimpleNamespace(first=lambda: addon)),
        patch("apps.events.models.EventAddonVariant.objects.filter", side_effect=find_variant),
        patch("apps.events.addons.remaining", return_value=stock),
        pytest.raises(OrderRefused) as error,
    ):
        _addons(SimpleNamespace(), items)

    assert error.value.status_code == status
    assert error.value.code == code
