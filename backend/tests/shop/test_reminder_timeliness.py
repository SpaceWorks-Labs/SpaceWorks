"""A pickup reminder is sent only while timely, and never twice within the normal gap."""
from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.apps import apps
from django.db import connection
from django.utils import timezone

from apps.makerspaces.models import Makerspace
from apps.shop.models import ShopOrder, ShopSettings
from apps.shop.services_pos import pos_sale
from apps.shop.tasks import due_reminders, remind, sweep_shop_task

from .helpers import line, manager, module_off, product, shop_space

pytestmark = pytest.mark.django_db
DAY = timedelta(days=1)


def paid_order(slug, age):
    space = shop_space(slug)
    staff = manager(space)
    _row, variant = product(space, staff)
    order = pos_sale(space, actor=staff, lines=[line(variant)])
    ShopOrder.objects.filter(pk=order.pk).update(status=ShopOrder.Status.PAID, paid_at=timezone.now() - age)
    return space, order


def sent(order):
    order.refresh_from_db()
    return order.reminders_sent


def at(moment):
    return patch("django.utils.timezone.now", return_value=moment)


def test_an_old_order_gets_no_reminder():
    _space, order = paid_order("shop-remind-old", 40 * DAY)
    assert due_reminders(10) == [] and remind(order.pk) is False and sent(order) == 0


def test_turning_the_shop_back_on_later_sends_nothing_old():
    space, order = paid_order("shop-remind-back-on", 4 * DAY)
    modules = list(space.enabled_modules)
    module_off(space)
    assert sweep_shop_task() == 0
    Makerspace.objects.filter(pk=space.pk).update(enabled_modules=modules)
    with at(timezone.now() + 90 * DAY):
        assert due_reminders(10) == [] and remind(order.pk) is False
    assert sent(order) == 0


def test_a_missed_first_step_and_a_due_second_step_send_one_reminder():
    _space, order = paid_order("shop-remind-catch-up", 7 * DAY + timedelta(hours=1))
    with patch("apps.shop.notices.buyer_notice") as notice:
        assert due_reminders(10) == [order.pk] and remind(order.pk) is True
        assert due_reminders(10) == [] and remind(order.pk) is False
    assert sent(order) == 2 and notice.call_count == 1


def test_the_normal_case_sends_at_day_three_and_day_seven():
    _space, order = paid_order("shop-remind-normal", 3 * DAY + timedelta(hours=1))
    with patch("apps.shop.notices.buyer_notice"):
        assert due_reminders(10) == [order.pk] and remind(order.pk) is True and sent(order) == 1
        with at(timezone.now() + 4 * DAY):
            assert due_reminders(10) == [order.pk] and remind(order.pk) is True
    assert sent(order) == 2


def test_a_late_first_reminder_holds_the_second_back_for_the_normal_gap():
    _space, order = paid_order("shop-remind-gap", 5 * DAY + timedelta(hours=12))
    start = timezone.now()
    with patch("apps.shop.notices.buyer_notice"):
        assert remind(order.pk) is True
        with at(start + 2 * DAY):  # day seven and a half: due, but only two days after the first
            assert due_reminders(10) == [] and remind(order.pk) is False
        with at(start + 4 * DAY + timedelta(minutes=1)):
            assert due_reminders(10) == [order.pk] and remind(order.pk) is True
    assert sent(order) == 2


@pytest.mark.parametrize("past_gap, goes", [(-1, False), (0, True), (1, True)])
def test_the_hold_back_ends_exactly_one_gap_after_the_reminder_that_was_sent(past_gap, goes):
    from apps.audit.models import AuditLog
    from apps.audit.services import record

    space, order = paid_order(f"shop-remind-edge-{past_gap + 1}", 4 * DAY)
    record(None, "shop.reminder_sent", makerspace=space, target=order, meta={"step": 1})
    reminded = AuditLog.objects.get(action="shop.reminder_sent", target_id=str(order.pk)).created_at
    # The second step (day 7) is due and timely when the normal gap of four days is over.
    ShopOrder.objects.filter(pk=order.pk).update(reminders_sent=1, paid_at=reminded - 3 * DAY - timedelta(hours=1))
    with at(reminded + 4 * DAY + timedelta(microseconds=past_gap)), patch("apps.shop.notices.buyer_notice"):
        assert due_reminders(10) == ([order.pk] if goes else [])
        assert remind(order.pk) is goes
    assert sent(order) == (2 if goes else 1)


@pytest.mark.parametrize("saved, age, marked", [(False, 4, 1), (False, 40, 2), (False, 1, 0), (True, 40, 0)])
def test_the_update_marks_steps_that_had_already_passed(saved, age, marked):
    space, order = paid_order(f"shop-remind-update-{int(saved)}-{age}", age * DAY)
    if saved:
        ShopSettings.objects.create(makerspace=space)
    migration = import_module("apps.shop.migrations.0010_skip_overdue_reminders")
    migration.mark_passed_steps(apps, SimpleNamespace(connection=connection))
    assert sent(order) == marked
