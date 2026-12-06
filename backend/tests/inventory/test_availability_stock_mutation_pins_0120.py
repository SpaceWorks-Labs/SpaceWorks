"""Mutation pins (decision 457, MUT-A): the stock-edge observer and the daily stock snapshot."""
from datetime import date, datetime, timezone as dt_timezone
from unittest.mock import DEFAULT, patch

import pytest

from apps.audit.models import AuditLog
from apps.inventory import availability_stock
from apps.inventory.availability_stock import observe_stock, save_stock_change
from apps.inventory.models import InventoryProduct
from apps.inventory.models_tracking import InventoryStockSnapshot
from tests.return_helpers import make_product, make_space

pytestmark = pytest.mark.django_db

HOOKS = {
    "rose": "apps.inventory.notify_me.availability_rose",
    "low": "apps.inventory.availability_stock.notify_low_stock",
    "restock": "apps.inventory.availability_stock._auto_restock",
    "waitlist": "apps.inventory.availability_stock._waitlist",
}


def edge(previous, new, *, point=0, consumable=False, archived=False, fields=("available_quantity", "updated_at")):
    """Save one available_quantity edge `previous` -> `new` and report which hooks fired."""
    space = make_space(f"asp-{previous}-{new}-{point}-{int(consumable)}-{int(archived)}-{len(fields)}")
    product = make_product(space, total_quantity=100, available_quantity=previous, reorder_point=point,
                           is_consumable=consumable, is_archived=archived)
    product.available_quantity = new
    fired = {}
    patches = {name: patch(path) for name, path in HOOKS.items()}
    mocks = {name: p.start() for name, p in patches.items()}
    try:
        save_stock_change(product, update_fields=list(fields))
    finally:
        for p in patches.values():
            p.stop()
    for name, mock in mocks.items():
        fired[name] = mock.call_args_list
    return product, fired


@pytest.mark.parametrize("point, previous, new, archived, expected", [
    (5, 6, 5, False, True),    # crosses down onto the reorder point
    (5, 6, 4, False, True),    # crosses down through it
    (5, 5, 4, False, False),   # was already at the point: not a new crossing
    (5, 10, 6, False, False),  # still above the point
    (0, 1, 0, False, False),   # no reorder point configured
    (5, 6, 5, True, False),    # archived products never alert
])
def test_the_low_stock_alert_fires_only_on_the_downward_crossing(point, previous, new, archived, expected):
    product, fired = edge(previous, new, point=point, archived=archived)
    assert len(fired["low"]) == (1 if expected else 0)
    if expected:
        assert fired["low"][0].args == (product,)


@pytest.mark.parametrize("point, previous, new, consumable, expected", [
    (5, 6, 5, True, True),
    (5, 5, 4, True, True),     # unlike the alert, any fall to or below the point restocks
    (5, 10, 5, True, True),
    (5, 10, 6, True, False),   # still above the point
    (5, 3, 3, True, False),    # no change: not a fall
    (0, 1, 0, True, False),    # no reorder point
    (5, 6, 5, False, False),   # only consumables auto-restock
])
def test_a_consumable_restocks_when_it_falls_to_or_below_its_point(point, previous, new, consumable, expected):
    product, fired = edge(previous, new, point=point, consumable=consumable)
    assert len(fired["restock"]) == (1 if expected else 0)
    if expected:
        assert fired["restock"][0].args == (product,)


@pytest.mark.parametrize("previous, new, expected", [(1, 2, True), (2, 2, False), (3, 2, False)])
def test_the_waitlist_hears_only_a_rise(previous, new, expected):
    product, fired = edge(previous, new)
    assert len(fired["waitlist"]) == (1 if expected else 0)
    if expected:
        assert fired["waitlist"][0].args == (product,)


def test_the_notify_me_hook_gets_the_committed_previous_value_not_the_instance_value():
    space = make_space("asp-previous")
    product = make_product(space, total_quantity=100, available_quantity=10)
    InventoryProduct.objects.filter(pk=product.pk).update(available_quantity=7)  # the instance still says 10
    product.available_quantity = 8
    with patch(HOOKS["rose"]) as rose, patch(HOOKS["waitlist"]) as waitlist:
        save_stock_change(product, update_fields=["available_quantity", "updated_at"])
    rose.assert_called_once_with(product, 7)
    waitlist.assert_called_once_with(product)
    assert InventoryProduct.objects.get(pk=product.pk).available_quantity == 8


def test_a_save_that_leaves_available_alone_fires_no_edge_hook_and_saves_only_those_fields():
    space = make_space("asp-other-fields")
    product = make_product(space, total_quantity=100, available_quantity=4, issued_quantity=0, reorder_point=5,
                           is_consumable=True)
    product.available_quantity = 1  # an unsaved change that must not leak into the database
    product.issued_quantity = 3
    with patch.multiple("apps.inventory.availability_stock", notify_low_stock=DEFAULT,
                        _auto_restock=DEFAULT, _waitlist=DEFAULT) as hooks, \
            patch(HOOKS["rose"]) as rose:
        save_stock_change(product, update_fields=["issued_quantity", "updated_at"])
    assert all(not mock.called for mock in hooks.values()) and not rose.called
    row = InventoryProduct.objects.get(pk=product.pk)
    assert (row.available_quantity, row.issued_quantity) == (4, 3)


def test_auto_restock_schedules_only_while_the_procurement_module_is_runtime_active():
    space = make_space("asp-restock")
    product = make_product(space, total_quantity=10, available_quantity=2)
    with patch("apps.separability.registry.runtime_active", return_value=False) as active, \
            patch("apps.procurement.auto_drafts.schedule_product") as schedule:
        availability_stock._auto_restock(product)
    active.assert_called_once_with("procurement")
    schedule.assert_not_called()
    with patch("apps.separability.registry.runtime_active", return_value=True), \
            patch("apps.procurement.auto_drafts.schedule_product") as schedule:
        availability_stock._auto_restock(product)
    schedule.assert_called_once_with(product.pk)


def test_the_waitlist_hook_hands_the_product_to_the_waitlist_module():
    space = make_space("asp-waitlist")
    product = make_product(space)
    with patch("apps.hardware_requests.waitlist.stock_rose") as rose:
        availability_stock._waitlist(product)
    rose.assert_called_once_with(product)


def test_the_low_stock_adapter_returns_the_notification_and_swallows_its_failure():
    space = make_space("asp-adapter")
    product = make_product(space)
    with patch("apps.inventory.notifications_p2.notify_stock", return_value="sent") as notify:
        assert availability_stock.notify_low_stock(product) == "sent"
    notify.assert_called_once_with(product)
    with patch("apps.inventory.notifications_p2.notify_stock", side_effect=RuntimeError("mail down")):
        assert availability_stock.notify_low_stock(product) is None


# ---- observe_stock ----------------------------------------------------------------------------------------


def _now(day=17, hour=1):
    return datetime(2026, 10, day, hour, tzinfo=dt_timezone.utc)


def test_observe_stock_snapshots_each_live_product_once_per_tenant_day_and_audits_the_count():
    space = make_space("asp-observe")
    space.timezone = "America/Los_Angeles"
    space.save(update_fields=["timezone"])
    other = make_space("asp-observe-other")
    empty = make_product(space, "Empty", total_quantity=5, available_quantity=0, issued_quantity=5, reorder_point=2)
    low = make_product(space, "Low", total_quantity=6, available_quantity=1, issued_quantity=2, reorder_point=2)
    edge_ok = make_product(space, "Edge", total_quantity=4, available_quantity=2, reorder_point=2)
    make_product(space, "Archived", total_quantity=3, available_quantity=3, is_archived=True)
    make_product(other, "Elsewhere", total_quantity=3, available_quantity=3)
    assert observe_stock(space, now=_now()) == 3
    rows = {row.product_id: row for row in InventoryStockSnapshot.objects.filter(makerspace=space)}
    assert set(rows) == {empty.pk, low.pk, edge_ok.pk}
    for product, expected in ((empty, (0, 5, 5, True, True)), (low, (1, 2, 6, False, True)),
                              (edge_ok, (2, 0, 4, False, False))):
        row = rows[product.pk]
        assert row.local_day == date(2026, 10, 16)  # 01:00 UTC is still the 16th in Los Angeles
        assert (row.available, row.issued, row.total, row.out_of_stock, row.below_reorder) == expected
    log = AuditLog.objects.get(action="inventory.stock_observed", makerspace=space)
    assert log.meta == {"local_day": "2026-10-16", "product_count": 3} and log.actor_id is None
    assert InventoryStockSnapshot.objects.filter(makerspace=other).count() == 0


def test_observe_stock_is_idempotent_within_a_day_and_silent_when_nothing_new():
    space = make_space("asp-observe-twice")
    make_product(space, total_quantity=3, available_quantity=3)
    assert observe_stock(space, now=_now()) == 1
    assert observe_stock(space, now=_now()) == 0
    assert AuditLog.objects.filter(action="inventory.stock_observed", makerspace=space).count() == 1
    assert observe_stock(space, now=_now(day=19)) == 1
    assert AuditLog.objects.filter(action="inventory.stock_observed", makerspace=space).count() == 2
