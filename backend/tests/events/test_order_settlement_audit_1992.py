from decimal import Decimal

import pytest
from django.urls import reverse

from apps.events.addons import create_addon
from apps.events.models import EventOrder, EventPassType
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff, order_payment, place, settle_offline, ticketed_event, verified
from tests.events.test_series_passes import _series

pytestmark = pytest.mark.django_db


def test_unheld_addon_stock_is_rechecked_on_payment(django_capture_on_commit_callbacks):
    space = l6_space(features=["events.orders", "events.addons"])
    _, event, staff, ticket = ticketed_event(space)
    addon = create_addon(event, actor=staff, name="Lunch", kind="meal", amount=Decimal("2.00"), stock=1)
    for name in ("first", "second"):
        response = place(verified(name), event, [{"ticket_type_id": ticket.pk, "quantity": 1}],
                         addons=[{"addon_id": addon.pk, "quantity": 1}])
        assert response.status_code == 201

    first, second = EventOrder.objects.order_by("pk")
    for order in (first, second):
        with django_capture_on_commit_callbacks(execute=True):
            settle_offline(order_payment(order), staff)

    first.refresh_from_db()
    second.refresh_from_db()
    assert first.status == EventOrder.Status.PAID
    assert second.status == EventOrder.Status.UNFULFILLED
    assert second.dues.get().kind == "unfulfilled"


def test_unheld_pass_capacity_is_rechecked_on_payment(django_capture_on_commit_callbacks):
    space = l6_space(features=["events.orders", "events.series_passes"])
    staff = make_staff(space)
    series = _series(space, staff)
    pass_type = EventPassType.objects.create(
        makerspace=space, series=series, name="Season", amount=Decimal("30.00"), capacity=1,
    )
    url = reverse("member-series-passes", kwargs={"makerspace_id": space.pk, "series_id": series.pk})
    for name in ("first", "second"):
        response = client_for(verified(name)).post(url, {"pass_type_id": pass_type.pk}, format="json")
        assert response.status_code == 201

    first, second = EventOrder.objects.order_by("pk")
    for order in (first, second):
        with django_capture_on_commit_callbacks(execute=True):
            settle_offline(order_payment(order), staff)

    first.refresh_from_db()
    second.refresh_from_db()
    assert first.status == EventOrder.Status.PAID
    assert second.status == EventOrder.Status.UNFULFILLED
    assert second.dues.get().kind == "unfulfilled"
