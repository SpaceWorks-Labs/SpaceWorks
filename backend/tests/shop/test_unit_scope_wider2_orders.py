"""unit-scope-wider-2 F1, F9 (decision 2304): orders of people outside the unit of a limited shop manager.

The case marked `django_db` needs PostgreSQL; the others do not.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from django.http import Http404
from django.utils import timezone

from apps.makerspaces import colleague_names
from apps.shop import receipts, services_orders, services_pos, services_returns, unit_scope, views_staff_orders as views
from apps.shop.models import ShopOrder, ShopStockMovement
from apps.shop.serializers_staff import ShopMovementSerializer
from tests.admin_api.unit_scope_3_support import A, ACTOR, limits  # noqa: F401

FAR = 88


def _order(**fields):
    return ShopOrder(**{"pk": 5, "makerspace_id": 7, "buyer_id": FAR, "status": "paid", "channel": "online",
                        "created_at": timezone.now(), **fields})


@pytest.fixture
def orders(limits, monkeypatch):  # noqa: F811
    """The staff order routes over one unsaved order; `done` lists what reached a service."""
    state = NS(order=_order(), done=[], limits=limits)
    limits.narrow = {A.MANAGE_SHOP, A.SELL_SHOP}
    monkeypatch.setattr(views, "order_for", lambda request, pk, action=None: state.order)
    monkeypatch.setattr(views, "require_feature", lambda *args: None)
    monkeypatch.setattr(ShopOrder, "makerspace", NS(pk=7))
    monkeypatch.setattr(ShopOrder, "buyer", NS(email="far@example.com"))
    monkeypatch.setattr(views, "_out", lambda request, order: NS(status_code=200, data=state.shown))
    state.shown = {}
    for module, name in ((services_orders, "cancel_unpaid"), (services_orders, "cancel_uncollected"),
                         (services_returns, "record_return"), (services_pos, "collect_payment"),
                         (receipts, "email_receipt")):
        monkeypatch.setattr(module, name, lambda *args, _name=name, **kwargs: state.done.append(_name) or {})

    # Nobody else is in the unit.
    def outside(actor, space_id, user_id, action):
        if action in limits.narrow:
            raise Http404()
    monkeypatch.setattr(unit_scope, "require_user_in_scope", outside)
    monkeypatch.setattr(unit_scope, "allowed_user_ids",
                        lambda actor, space_id, action: set() if action in limits.narrow else None)
    return state


def _post(view, **data):
    return view().post(NS(user=ACTOR, data=data, headers={}), 5)


ROWS = [{"line_id": 1, "quantity": 1, "disposition": "restock"}]


@pytest.mark.parametrize("view, status, data", [
    (views.ShopOrderCancelView, "held", {}),
    (views.ShopOrderCancelView, "paid", {"reason": "changed mind"}),
    (views.ShopOrderReturnView, "collected", {"rows": ROWS}),
    (views.ShopOrderReceiptView, "collected", {"email": "me@elsewhere.example"}),
])
@pytest.mark.parametrize("buyer", [FAR, None])
def test_an_order_from_outside_the_unit_is_not_cancelled_returned_or_mailed_elsewhere(orders, view, status, data, buyer):
    orders.order = _order(status=status, buyer_id=buyer)
    with pytest.raises(Http404):
        _post(view, **data)
    assert orders.done == []
    orders.limits.narrow = set()
    _post(view, **data)
    assert len(orders.done) == 1


def test_the_receipt_still_goes_to_the_orders_own_address(orders):
    _post(views.ShopOrderReceiptView)
    _post(views.ShopOrderReceiptView, email="FAR@example.com")
    assert orders.done == ["email_receipt", "email_receipt"]


@pytest.mark.parametrize("fields, allowed", [
    ({}, True),
    ({"created_by_id": 99}, False),  # a colleague's sale
    ({"channel": "online"}, False),
    ({"created_at": timezone.now() - timedelta(hours=2)}, False),
])
def test_a_cashier_may_undo_and_mail_the_sale_they_just_made(orders, fields, allowed):
    orders.order = _order(**{"buyer_id": None, "channel": "pos", "created_by_id": ACTOR.pk, "status": "collected", **fields})
    for view, data in ((views.ShopOrderReturnView, {"rows": ROWS}),
                       (views.ShopOrderReceiptView, {"email": "guest@example.com"})):
        if allowed:
            _post(view, **data)
        else:
            with pytest.raises(Http404):
                _post(view, **data)
    assert bool(orders.done) is allowed
    assert unit_scope.buyer_outside_unit(ACTOR, orders.order, {}) is not allowed


def test_taking_a_payment_shows_no_contact_details_of_an_outsider(orders):
    for outside, email in ((True, ""), (False, "far@example.com")):
        orders.shown = {"buyer_outside_unit": outside, "buyer_email": "far@example.com", "guest_email": ""}
        assert _post(views.ShopOrderTakePaymentView, method="cash").data["buyer_email"] == email
    assert orders.done == ["collect_payment", "collect_payment"]


def test_stock_history_leaves_out_a_colleague_of_another_unit(monkeypatch):
    seen = NS(ids={4})
    monkeypatch.setattr(colleague_names, "visible_user_ids", lambda actor, space_id, action: seen.ids)

    def name(pk):
        row = NS(actor_id=pk, actor=pk and NS(pk=pk, username=f"user{pk}"), makerspace_id=7)
        return ShopMovementSerializer(ShopStockMovement(), context={"request": NS(user=ACTOR)}).get_actor_name(row)
    assert [name(4), name(ACTOR.pk), name(9), name(None)] == ["user4", "user3", "A colleague", ""]
    seen.ids = None
    assert name(9) == "user9"


@pytest.mark.django_db(transaction=True)
def test_the_routes_refuse_an_outsiders_order():
    from tests.shop.test_unit_scope_wider2 import shop_world
    world, limited, boss = shop_world("usw2-orders")
    far, near = (ShopOrder.objects.create(makerspace=world.space, buyer=member.user, currency="usd", status="held",
                                          pickup_code=code)
                 for member, code in ((world.far, "FAR1"), (world.near, "NEAR1")))
    url = lambda order, act="": f"/api/v1/admin/shop/orders/{order.pk}/{act}"  # noqa: E731
    assert limited.get(url(far)).json()["buyer_outside_unit"] is True
    assert limited.get(url(near)).json()["buyer_outside_unit"] is False
    assert boss.get(url(far)).json()["buyer_outside_unit"] is False
    assert limited.post(url(far, "cancel/"), {}, format="json").status_code == 404
    far.refresh_from_db()
    assert far.status == "held"
    assert limited.post(url(near, "cancel/"), {}, format="json").status_code == 200
    assert boss.post(url(far, "cancel/"), {}, format="json").status_code == 200
