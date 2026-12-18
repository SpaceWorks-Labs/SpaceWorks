"""Real order/cash workflows crossed with every stored status, including replay."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.inventory import availability
from apps.shop import services_cash, services_orders
from apps.shop.errors import ShopRefused
from apps.shop.models import ShopCashSession, ShopOrder, ShopOrderLine, ShopStockMovement
from tests.accounts.account_factories import make_staff
from tests.census.discovery_census_D10 import choices
from tests.census.support_census_D10 import snapshot
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.shop.helpers import product

pytestmark = [pytest.mark.django_db, pytest.mark.area_shop, pytest.mark.area_payments_ledger]
RULES = {
    "mark_ready": ({"paid"}, "ready", "order_not_collectable", "shop.order_ready"),
    "collect": ({"paid", "ready"}, "collected", "order_not_collectable", "shop.order_collected"),
    "cancel_unpaid": ({"held", "awaiting_payment"}, "cancelled", "order_not_cancellable", "shop.order_cancelled"),
    "cancel_uncollected": ({"paid", "ready"}, "cancelled", "order_not_cancellable", "shop.order_cancelled"),
    "lapse": ({"held", "awaiting_payment"}, "cancelled", None, "shop.order_cancelled"),
}
NOOP_EXEMPTIONS = {
    "lapse": "The sweeper returns non-open or not-yet-expired orders unchanged; it does not reject them.",
}


@pytest.fixture
def shop_world(db):
    space = live_space("d10-shop", MODULE_KEYS)
    actor = make_staff(space, username="d10-shop-manager")
    checker = make_staff(space, username="d10-shop-checker")
    _, variant = product(space, actor, price="0", stock=8)
    return SimpleNamespace(space=space, actor=actor, checker=checker, variant=variant)


def order_in_state(w, status):
    now = timezone.now()
    row = ShopOrder.objects.create(makerspace=w.space, status=status, channel="online",
        pickup_code="D10ORDER", currency="inr", expires_at=now - timedelta(minutes=1),
        paid_at=now - timedelta(days=40) if status in {"paid", "ready", "collected"} else None,
        collected_at=now - timedelta(days=39) if status == "collected" else None)
    ShopOrderLine.objects.create(order=row, variant=w.variant, label="Free workshop item",
        quantity=1, unit_amount=0, line_total=0)
    # Starting states are fixtures; every observed movement uses availability.
    if status in {"paid", "ready", "collected"}:
        availability.sell_shop_stock(row, [(w.variant, 1)], actor=w.actor, reason="D10 fixture sale")
    elif status in {"held", "awaiting_payment"}:
        availability.hold_shop_checkout(row, [(w.variant, 1)], expires_at=row.expires_at)
    return row


def invoke(operation, row, w):
    if operation == "lapse":
        return services_orders.lapse(row.pk)
    return getattr(services_orders, operation)(row, actor=w.actor)


@pytest.mark.parametrize("operation", sorted(RULES))
def test_order_command_from_every_real_status(shop_world, operation):
    w = shop_world
    allowed, destination, code, action = RULES[operation]
    for status in choices(ShopOrder):
        with rolled_back():
            row = order_in_state(w, status)
            before, audits, movements = snapshot(), AuditLog.objects.count(), ShopStockMovement.objects.count()
            if status not in allowed:
                if operation in NOOP_EXEMPTIONS:
                    result = invoke(operation, row, w)
                    assert (result.pk, result.status) == (row.pk, status)
                else:
                    with pytest.raises(ShopRefused) as failure:
                        invoke(operation, row, w)
                    assert response_pair(workflow_exception_handler(failure.value, {})) == (409, code)
                assert snapshot() == before
                assert AuditLog.objects.count() == audits
                continue
            result = invoke(operation, row, w)
            row.refresh_from_db()
            w.variant.refresh_from_db()
            assert (result.pk, row.status) == (row.pk, destination)
            assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [action]
            assert (w.variant.on_hand, w.variant.held) == (
                7 if operation in {"mark_ready", "collect"} else 8, 0)
            assert ShopStockMovement.objects.count() == movements + int(operation == "cancel_uncollected")
            after = snapshot()
            if operation in NOOP_EXEMPTIONS:
                assert invoke(operation, row, w).status == destination
            else:
                with pytest.raises(ShopRefused) as failure:
                    invoke(operation, row, w)
                assert response_pair(workflow_exception_handler(failure.value, {})) == (409, code)
            assert snapshot() == after


@pytest.mark.parametrize("operation", ["close_cash", "confirm_cash"])
@pytest.mark.parametrize("maker_checker", [False, True])
def test_cash_command_from_every_real_status(shop_world, operation, maker_checker):
    w = shop_world
    features = set(w.space.enabled_features)
    features = features | {"billing.maker_checker"} if maker_checker else features - {"billing.maker_checker"}
    type(w.space).objects.filter(pk=w.space.pk).update(enabled_features=sorted(features))
    w.space.refresh_from_db()
    for status in choices(ShopCashSession):
        with rolled_back():
            row = ShopCashSession.objects.create(makerspace=w.space, status=status, currency="inr",
                opened_by=w.actor, closed_by=w.actor, opening_float=10, counted_cash=12, expected_cash=10,
                variance=2, closed_at=timezone.now() if status == "closed" else None)
            before, audits = snapshot(), AuditLog.objects.count()
            def call():
                if operation == "close_cash":
                    return services_cash.close_cash(row, actor=w.actor, counted_cash="12", note="D10 counted")
                return services_cash.confirm_cash(row, actor=w.checker)
            allowed = "open" if operation == "close_cash" else "closing"
            if status != allowed:
                with pytest.raises(ShopRefused) as failure:
                    call()
                assert response_pair(workflow_exception_handler(failure.value, {})) == (
                    409, "cash_session_closed" if operation == "close_cash" else "cash_session_check")
                assert snapshot() == before
                assert AuditLog.objects.count() == audits
                continue
            result = call()
            row.refresh_from_db()
            proposed = operation == "close_cash" and maker_checker
            assert (result.pk, row.status, row.expected_cash, row.counted_cash, row.variance) == (
                row.pk, "closing" if proposed else "closed", Decimal("10"), Decimal("12"), Decimal("2"))
            assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [
                "shop.cash_session_close_proposed" if proposed else "shop.cash_session_closed"]
            assert row.confirmed_by_id == (None if proposed else w.actor.pk if operation == "close_cash" else w.checker.pk)
