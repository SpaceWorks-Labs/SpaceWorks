"""Shop module and charging switches refuse before writes and restore identical stock."""
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.payments.models import ManualSettlement, Payment
from apps.shop.models import ShopOrder, ShopStockMovement, ShopVariant
from tests.payments.route_support_cx11b_g5 import no_domain_writes
from tests.shop.helpers import client, line, product, shop_manager, shop_space, switch
from tests.shop.test_native_shop_limits_cx7 import native_staff_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_shop, pytest.mark.area_payments_ledger]


def snapshot():
    return tuple(list(model.objects.order_by("pk").values()) for model in (
        ShopOrder, ShopVariant, ShopStockMovement, Payment, ManualSettlement, AuditLog))


@pytest.mark.parametrize("surface", ["web", "apple", "android"])
@pytest.mark.parametrize("key,status,code", [("shop", 404, "module_disabled"),
    ("charges.shop", 409, "charges_off"), ("charges.enabled", 409, "charges_off")])
def test_switch_off_attempted_write_fence_and_restore_same_sale(surface, key, status, code, settings, monkeypatch):
    space = shop_space("wp5-shop-switch")
    if surface == "web":
        actor = shop_manager(space)
        caller = client(actor)
    else:
        caller, actor = native_staff_client(space, surface, settings, monkeypatch)
    _, variant = product(space, actor, price="9.99", stock=2, name="قطعة 🔧")
    field = "enabled_modules" if key == "shop" else "enabled_features"
    original = list(getattr(space, field))
    setattr(space, field, [value for value in original if value != key])
    space.save(update_fields=[field])
    url = f"/api/v1/admin/makerspaces/{space.pk}/shop/pos/sale/"
    body = {"lines": [line(variant)], "method": "upi", "reference": "WP5-RESTORE"}
    before = snapshot()
    with no_domain_writes():
        refused = caller.post(url, body, format="json")
    assert (refused.status_code, refused.json()["code"]) == (status, code)
    assert snapshot() == before
    setattr(space, field, original)
    space.save(update_fields=[field])
    restored = caller.post(url, body, format="json")
    assert restored.status_code == 201
    payment = Payment.objects.get(makerspace=space)
    assert (payment.amount, payment.provider, payment.status) == (Decimal("9.99"), "unclaimed", "paid_offline")
    receipt = ManualSettlement.objects.get(payment=payment)
    assert (receipt.amount, receipt.currency, receipt.reference) == (Decimal("9.99"), payment.currency, "WP5-RESTORE")
    variant.refresh_from_db()
    assert (variant.on_hand, variant.held) == (1, 0)
    assert ShopStockMovement.objects.filter(variant=variant, kind="sale").count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="shop.pos_sale").count() == 1
