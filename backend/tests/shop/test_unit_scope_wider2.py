"""unit-scope-wider-2 (decision 2304): what a unit limit closes in the shop.

The cases marked `django_db` need PostgreSQL; the others do not.
"""
from unittest.mock import create_autospec
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from django.utils import timezone

from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import StaffUnitScope
from apps.shop import services_cash, views_staff_pos
from apps.shop.models import ShopCashSession
from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    A, ACTOR, SPACE, forbids, limits, refused, three,
)
from tests.return_helpers import authenticated_client
from tests.shop.helpers import BASE, staff

SHOP = (*BASE, "shop.cash_up", "shop.returns", "shop.receipts", "billing.tax", "shop.tax")


def _get(view, **query):
    return view().get(NS(user=ACTOR, query_params=query), makerspace_id=7)


def test_the_shop_report_is_for_the_whole_space(limits, monkeypatch):
    from apps.operations import reports_shop
    monkeypatch.setattr(views_staff_pos, "staff_space", lambda *args, **kwargs: SPACE)
    monkeypatch.setattr(reports_shop, "shop_summary", lambda *args: {})
    monkeypatch.setattr(views_staff_pos, "ShopReportSerializer", lambda payload: NS(data=payload))
    assert _get(views_staff_pos.ShopReportView).status_code == 200
    limits.narrow = {A.MANAGE_SHOP}
    assert refused(_get, views_staff_pos.ShopReportView)


def test_only_whole_space_staff_confirm_a_count(limits, monkeypatch):
    session = NS(pk=1, status=ShopCashSession.Status.CLOSING, closed_by_id=99, makerspace_id=7)
    locked = NS(select_for_update=lambda **kwargs: NS(get=lambda: session))
    monkeypatch.setattr(services_cash, "lock_related_makerspaces", create_autospec(services_cash.lock_related_makerspaces, side_effect=lambda *args, **kwargs: locked))
    monkeypatch.setattr(services_cash, "_finish", lambda row, actor: "closed")
    confirm = services_cash.confirm_cash.__wrapped__
    limits.narrow = {A.MANAGE_SHOP}
    assert confirm(session, actor=ACTOR) == "closed"  # finance held for the whole space is enough
    limits.narrow = {A.MANAGE_SHOP, A.RECORD_PAYMENT}
    assert refused(confirm, session, actor=ACTOR)


def test_an_open_drawer_hides_its_expected_total_from_limited_staff(limits, monkeypatch):
    from apps.shop.serializers_cash import ShopCashSessionSerializer
    monkeypatch.setattr(services_cash, "expected_cash", lambda session, **_more: (Decimal("740.00"), 0, 0))
    session = ShopCashSession(pk=1, makerspace_id=7, status=ShopCashSession.Status.OPEN, currency="inr", opening_float=0)
    shown = lambda: ShopCashSessionSerializer(session, context={"request": NS(user=ACTOR)}).data  # noqa: E731
    assert shown()["expected_now"] == "740.00"
    limits.narrow = {A.MANAGE_SHOP, A.VIEW_FINANCE}
    assert "expected_now" not in shown() and "variance" not in shown()


def test_a_colleagues_drawer_being_counted_shows_limited_staff_no_totals(limits):
    from apps.shop.serializers_cash import ShopCashSessionSerializer
    totals = ("expected_cash", "counted_cash", "variance")

    def shown(**fields):
        session = ShopCashSession(**{"pk": 1, "makerspace_id": 7, "status": ShopCashSession.Status.CLOSING,
                                     "currency": "inr", "opening_float": 0, "expected_cash": 50, "counted_cash": 40,
                                     "variance": -10, "opened_by_id": 98, "closed_by_id": 99, **fields})
        data = ShopCashSessionSerializer(session, context={"request": NS(user=ACTOR)}).data
        return [name for name in totals if name in data]
    assert shown() == list(totals)
    limits.narrow = {A.MANAGE_SHOP, A.SELL_SHOP, A.RECORD_PAYMENT, A.VIEW_FINANCE}
    assert shown() == []
    assert shown(opened_by_id=ACTOR.pk) == shown(closed_by_id=ACTOR.pk) == list(totals)


def shop_world(slug):
    """(world, limited shop manager, whole-space boss): the lead is a shop manager limited to one unit."""
    world, _lead, boss, _unlimit = three(slug, *SHOP, modules=("shop",))
    seller = staff(world.space, "shop_manager")
    StaffUnitScope.objects.create(makerspace=world.space, unit=world.inside,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=world.space, user=seller))
    world.seller = seller
    return world, authenticated_client(seller), boss


@pytest.mark.django_db(transaction=True)
def test_report_drawer_history_and_confirming_are_whole_space():
    world, limited, boss = shop_world("usw2-cash")
    space = world.space.pk
    report = f"/api/v1/admin/makerspaces/{space}/shop/report/"
    assert forbids(limited.get(report)) and boss.get(report).status_code == 200
    now = timezone.now()
    past = ShopCashSession.objects.create(makerspace=world.space, currency="usd", opening_float=0, opened_by=world.boss,
                                          closed_by=world.boss, status="closed", closed_at=now - timedelta(days=1),
                                          expected_cash=50, counted_cash=50, variance=0)
    waiting = ShopCashSession.objects.create(makerspace=world.space, currency="usd", opening_float=0,
                                             opened_by=world.boss, closed_by=world.boss, status="closing",
                                             closing_at=now, expected_cash=50, counted_cash=40, variance=-10)
    drawers = f"/api/v1/admin/makerspaces/{space}/shop/cash-sessions/"
    seen = lambda client: {row["id"]: row for row in client.get(drawers).json()["results"]}  # noqa: E731
    assert set(seen(limited)) == {waiting.pk} and set(seen(boss)) == {past.pk, waiting.pk}
    assert "expected_cash" not in seen(limited)[waiting.pk] and "expected_cash" in seen(boss)[waiting.pk]
    assert forbids(limited.post(f"/api/v1/admin/shop/cash-sessions/{waiting.pk}/confirm/"))
    waiting.refresh_from_db()
    assert waiting.status == "closing"
    ShopCashSession.objects.filter(pk=waiting.pk).update(status="closed", closed_at=now)
    # Their own drawer: open, count blind, close.
    opened = limited.post(drawers, {"opening_float": "10.00"}, format="json")
    assert opened.status_code == 201 and "expected_now" not in seen(limited)[opened.json()["id"]]
    assert seen(boss)[opened.json()["id"]]["expected_now"] == "10.00"
    closed = limited.post(f"/api/v1/admin/shop/cash-sessions/{opened.json()['id']}/close/", {"counted_cash": "10.00"},
                          format="json")
    assert closed.status_code == 200, closed.content
