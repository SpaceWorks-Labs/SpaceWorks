import pytest

from apps.audit.models import AuditLog
from apps.payments.models import ManualSettlement, Payment
from apps.shop.models import ShopOrder, ShopStockMovement

from .helpers import client, line, product, shop_manager, shop_space

pytestmark = pytest.mark.django_db


def _sale(space, seller, variant, *, reference="cash-1"):
    return client(seller).post(
        f"/api/v1/admin/makerspaces/{space.pk}/shop/pos/sale/",
        {"lines": [line(variant)], "method": "cash", "reference": reference},
        format="json", HTTP_IDEMPOTENCY_KEY="desk-1",
    )


def test_retry_returns_original_sale_after_stock_and_cash_have_moved():
    space = shop_space("fp-b-pos-replay", "shop.cash_up")
    seller = shop_manager(space)
    _, variant = product(space, seller, stock=1)
    drawer = client(seller).post(f"/api/v1/admin/makerspaces/{space.pk}/shop/cash-sessions/",
                                 {"opening_float": "0"}, format="json")
    assert drawer.status_code == 201, drawer.data

    first = _sale(space, seller, variant)
    assert first.status_code == 201, first.data
    replay = _sale(space, seller, variant)
    assert replay.status_code == 201, replay.data
    assert replay.data["id"] == first.data["id"]
    order = ShopOrder.objects.get(makerspace=space)
    assert order.cash_session_id == drawer.data["id"]
    variant.refresh_from_db()
    assert variant.on_hand == 0
    assert ShopStockMovement.objects.filter(order=order, kind="sale").count() == 1
    payment = Payment.objects.get(makerspace=space, subject_type="shop_order")
    assert payment.subject_id == order.pk and payment.status == "paid_offline"
    assert ManualSettlement.objects.filter(payment=payment, method="cash").count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="shop.pos_sale").count() == 1


def test_key_refuses_a_changed_request_or_a_different_cashier():
    space = shop_space("fp-b-pos-conflict")
    seller, coworker = shop_manager(space), shop_manager(space, slug="fp-b-coworker")
    _, variant = product(space, seller)
    assert _sale(space, seller, variant).status_code == 201

    for response in (_sale(space, seller, variant, reference="cash-2"), _sale(space, coworker, variant)):
        assert response.status_code == 409, response.data
        assert response.data["code"] == "idempotency_key_reused"
    assert ShopOrder.objects.filter(makerspace=space).count() == 1


def test_two_spaces_can_use_the_same_key():
    ids = []
    for slug in ("fp-b-pos-a", "fp-b-pos-b"):
        space = shop_space(slug)
        seller = shop_manager(space)
        _, variant = product(space, seller)
        response = _sale(space, seller, variant)
        assert response.status_code == 201, response.data
        ids.append(response.data["id"])
    assert len(set(ids)) == 2
    assert ShopOrder.objects.filter(pk__in=ids, idempotency_key="desk-1").count() == 2
