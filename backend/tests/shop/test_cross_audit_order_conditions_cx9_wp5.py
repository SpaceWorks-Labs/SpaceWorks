"""Terminal shop operations fail exactly without stock, money or audit writes."""
import pytest
from django.db import DatabaseError, transaction
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.payments.models import ManualSettlement, Payment, Refund, RefundCase
from apps.shop.models import ShopCheckoutHold, ShopOrder, ShopStockMovement, ShopVariant
from apps.shop.services_pos import pos_sale
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_object_helpers import client_for
from tests.payments.route_support_cx11b_g5 import no_domain_writes, personal_client
from tests.shop.helpers import line
from tests.shop.route_fixtures_cx11b_g5 import seed

pytestmark = [pytest.mark.django_db, pytest.mark.area_shop, pytest.mark.area_payments_ledger]


def snapshot():
    return tuple(list(model.objects.order_by("pk").values()) for model in (
        ShopOrder, ShopVariant, ShopStockMovement, ShopCheckoutHold, Payment, ManualSettlement, Refund, RefundCase, AuditLog))


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation,code", [("order-ready", "order_not_collectable"),
    ("order-collect", "order_not_collectable"), ("order-take-payment", "order_not_payable"),
    ("order-cancel", "order_not_cancellable")])
def test_collected_order_refuses_forbidden_replayed_transition_with_no_writes(native, operation, code):
    s = seed(native)
    order = pos_sale(s.space, actor=s.actor, lines=[line(s.variant)], method="upi", reference="WP5")
    assert order.status == "collected"
    url = reverse("admin-shop-" + operation, kwargs={"pk": order.pk})
    body = {"order-collect": {"pickup_code": order.pickup_code},
            "order-take-payment": {"method": "upi", "reference": "WP5-RETRY"}}.get(operation, {})
    before = snapshot()
    for _ in range(2):
        with no_domain_writes():
            response = s.client.post(url, body, format="json")
        assert (response.status_code, response.json()["code"]) == (409, code)
        assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_stock_failure_rolls_back_all_domain_money_and_audit_rows(native):
    s = seed(native)
    before = snapshot()
    response = s.client.post(reverse("admin-shop-pos-sale", kwargs={"makerspace_id": s.space.pk}),
        {"lines": [line(s.variant, 9)], "method": "upi"}, format="json")
    assert (response.status_code, response.json()["code"]) == (409, "out_of_stock")
    assert response.json()["available"] == 8
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("roles,status,code", [
    (("space_manager",), 200, None), (("shop_manager",), 200, None),
    (("handover", "shop_manager"), 200, None),
    # Local staff with standing but without the action get 403 permission_denied (593).
    (("inventory_manager",), 403, "permission_denied"), (("machine_manager",), 403, "permission_denied"),
    (("event_manager",), 403, "permission_denied"), (("booking_manager",), 403, "permission_denied"),
    (("handover",), 403, "permission_denied"), (("technician",), 403, "permission_denied"),
    (("fundraising",), 403, "permission_denied"), (("member",), 404, "not_found"),
])
def test_every_builtin_and_handover_combination_keeps_shop_standing_before_switch(native, roles, status, code):
    s = seed(False)
    actor = staff_account(s.space, "wp5-shop-" + "-".join(roles), *roles)
    caller = personal_client(actor, s.space, native) if roles == ("member",) else client_for(actor, s.space, native)
    url = reverse("admin-shop-products", kwargs={"makerspace_id": s.space.pk})
    modules = list(s.space.enabled_modules)
    before = snapshot()
    for disabled in (False, True, False):
        s.space.enabled_modules = [key for key in modules if key != "shop"] if disabled else modules
        s.space.save(update_fields=["enabled_modules"])
        # The module gate answers before the action check for anyone with local standing (593, 656).
        # A native member grant never reaches a staff route: the route-class gate refuses it with the
        # same 403 whatever the switch says, before any module gate, so it discloses nothing.
        native_member = native and roles == ("member",)
        expected = (403, "permission_denied") if native_member else (404, "module_disabled") if disabled else (status, code)  # 733/1233: web member 404
        with no_domain_writes():
            response = caller.get(url)
        assert (response.status_code, response.json().get("code")) == expected
        if response.status_code == 200:
            assert response.json()["count"] == 1
            assert [row["id"] for row in response.json()["results"]] == [s.product.pk]
        assert snapshot() == before


@pytest.mark.parametrize("field,value", [("reason", "rewritten"), ("quantity", 99), ("balance_after", 99)])
def test_stock_movement_database_guard_rejects_bulk_history_rewrite(field, value):
    s = seed(False)
    movement = ShopStockMovement.objects.get(variant=s.variant)
    before = snapshot()
    with pytest.raises(DatabaseError, match="shop stock movements are append-only"), transaction.atomic():
        ShopStockMovement.objects.filter(pk=movement.pk).update(**{field: value})
    assert snapshot() == before
