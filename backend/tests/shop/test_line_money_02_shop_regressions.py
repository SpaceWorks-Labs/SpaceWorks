from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import Event
from apps.payments.models import Refund
from apps.shop.models import ShopCashSession, ShopOrder, ShopSettings
from apps.shop.services_cash import expected_cash
from apps.shop.services_pos import pos_sale
from apps.shop.services_returns import record_return
from apps.shop.tasks import due_reminders, remind
from tests.events.ticketing_helpers import open_event

from .helpers import client, line, manager, member, payment_for, product, shop_space, switch

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("hidden", [{"is_public": False}, {"page_state": Event.PageState.OFFLINE}])
def test_checkout_refuses_nonpublic_event_pickup(hidden):
    space = switch(shop_space("shop-private-pickup", "shop.online", "shop.event_pickup"), modules=("events",))
    _product, variant = product(space, manager(space))
    event = open_event(space)
    Event.objects.filter(pk=event.pk).update(**hidden)

    response = client(member(space)).post(f"/api/v1/public/m/{space.slug}/shop/orders/", {
        "lines": [line(variant)], "pickup_at": "event", "pickup_event_id": event.pk,
    }, format="json")

    assert (response.status_code, response.json()["code"]) == (400, "pickup_event_invalid")
    assert not ShopOrder.objects.filter(makerspace=space).exists()


def test_stock_refusal_hides_the_exact_count_until_the_product_opts_in():
    space = shop_space("shop-stock-refusal", "shop.online", "shop.holds", "shop.public_stock")
    row, variant = product(space, manager(space), stock=1)
    api = client(member(space))
    url = f"/api/v1/public/m/{space.slug}/shop/orders/"
    payload = {"lines": [line(variant, 2)]}

    hidden = api.post(url, payload, format="json")
    assert (hidden.status_code, hidden.json()["code"], hidden.json()["available"]) == (409, "out_of_stock", None)

    type(row).objects.filter(pk=row.pk).update(show_exact_stock=True)
    visible = api.post(url, payload, format="json")
    assert (visible.status_code, visible.json()["code"], visible.json()["available"]) == (409, "out_of_stock", 1)


def test_catalogue_rejects_duplicate_components_and_variants_from_another_product():
    space = shop_space("shop-nested-catalogue", "shop.bundles")
    actor = manager(space)
    kit, own = product(space, actor, kind="kit", bundle_mode=True)
    _part, other = product(space, actor)
    url = f"/api/v1/admin/shop/products/{kit.pk}/"

    for payload in (
        {"component_input": [line(other), line(other)]},
        {"variants": [{"id": other.pk, "price": "3.00"}]},
        {"kind": "merch"},
    ):
        response = client(actor).patch(url, payload, format="json")
        assert (response.status_code, response.json()["code"]) == (400, "variant_invalid")

    assert list(kit.variants.values_list("pk", flat=True)) == [own.pk]
    assert not kit.components.exists()


def _desk_order(space, staff):
    _row, variant = product(space, staff)
    return pos_sale(space, actor=staff, lines=[line(variant)])


def test_cash_up_uses_the_refund_receipt_date_even_if_it_was_entered_later():
    space = shop_space("shop-cash-refund-date")
    staff = manager(space)
    payment = payment_for(_desk_order(space, staff))
    drawer = ShopCashSession.objects.create(makerspace=space, currency=payment.currency,
                                             opening_float=Decimal("60.00"), opened_by=staff)
    moment = timezone.now() - timedelta(days=1)
    ShopCashSession.objects.filter(pk=drawer.pk).update(opened_at=moment - timedelta(hours=1))
    drawer.refresh_from_db()
    Refund.objects.create(payment=payment, provider=Refund.Provider.MANUAL, status=Refund.Status.SUCCEEDED,
                          amount=Decimal("10.00"), currency=payment.currency, method="cash", refunded_at=moment,
                          settled_at=timezone.now(), created_by=staff)

    assert expected_cash(drawer, until=moment + timedelta(hours=1)) == (Decimal("50.00"), 0, Decimal("10.00"))


def test_reminder_batch_skips_older_orders_that_are_not_due_and_rechecks_state():
    older_space = shop_space("shop-reminders-later")
    due_space = shop_space("shop-reminders-now")
    older = _desk_order(older_space, manager(older_space))
    due = _desk_order(due_space, manager(due_space))
    ShopSettings.objects.create(makerspace=older_space, first_reminder_days=5)
    ShopOrder.objects.filter(pk=older.pk).update(status=ShopOrder.Status.PAID, paid_at=timezone.now() - timedelta(days=4))
    ShopOrder.objects.filter(pk=due.pk).update(status=ShopOrder.Status.PAID, paid_at=timezone.now() - timedelta(days=3, hours=1))

    assert due_reminders(1) == [due.pk]
    ShopOrder.objects.filter(pk=due.pk).update(status=ShopOrder.Status.COLLECTED)
    with patch("apps.shop.notices.buyer_notice") as notice:
        assert remind(due.pk) is False
        notice.assert_not_called()
    due.refresh_from_db()
    assert due.reminders_sent == 0


def test_offer_reordering_records_one_audit_event_for_the_change():
    space = switch(shop_space("shop-offers-audit-order", "shop.event_pickup"), modules=("events",))
    staff = manager(space)
    event = open_event(space)
    _, first = product(space, staff)
    _, second = product(space, staff)
    url = f"/api/v1/admin/makerspaces/{space.pk}/shop/event-offers/{event.pk}/"

    for sequence in ([first.pk, second.pk], [second.pk, first.pk], [second.pk, first.pk]):
        response = client(staff).put(url, {"variant_ids": sequence}, format="json")
        assert (response.status_code, response.json()) == (200, {"variant_ids": sequence})

    rows = AuditLog.objects.filter(makerspace=space, action="shop.event_offers_set").order_by("pk")
    assert [row.meta["reordered"] for row in rows] == [0, 2]


def test_return_totals_are_read_once_and_include_previous_partial_returns():
    space = shop_space("shop-return-totals", "shop.returns")
    staff = manager(space)
    _, first = product(space, staff, price="7.00")
    _, second = product(space, staff, price="3.00")
    order = pos_sale(space, actor=staff, lines=[line(first, 2), line(second)])
    first_line, second_line = order.lines.order_by("pk")
    record_return(order, actor=staff, rows=[{"line_id": first_line.pk, "quantity": 1, "disposition": "restock"}])

    with CaptureQueriesContext(connection) as queries:
        returned = record_return(order, actor=staff, rows=[
            {"line_id": first_line.pk, "quantity": 1, "disposition": "restock"},
            {"line_id": second_line.pk, "quantity": 1, "disposition": "restock"},
        ])

    lookups = [query["sql"] for query in queries.captured_queries
               if '"shop_shoporderreturn"' in query["sql"] and "SUM(" in query["sql"]]
    assert len(lookups) == 1
    assert [row.amount for row in returned] == [Decimal("7.00"), Decimal("3.00")]
    order.refresh_from_db()
    assert order.status == ShopOrder.Status.REFUNDED
