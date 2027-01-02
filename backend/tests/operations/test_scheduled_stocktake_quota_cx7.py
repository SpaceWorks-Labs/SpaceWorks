"""Scheduled sessions consume the same monthly stocktake allowance as staff forms."""
from datetime import timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.operations import stocktake_discipline as discipline
from apps.operations.models import StocktakeSchedule, StocktakeSession
from tests.limits_0120.creator_races_cx7 import race_creators
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_stocktake]


def world():
    space = make_space("cx7-scheduled-quota")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"stocktake"})
    space.enabled_features = sorted(set(space.enabled_features) | {"stocktake.discipline"})
    space.resource_limit_overrides = {"stocktake_sessions_monthly": 1}
    space.save(update_fields=["enabled_modules", "enabled_features", "resource_limit_overrides"])
    due = timezone.localdate() - timedelta(days=1)
    rows = [StocktakeSchedule.objects.create(makerspace=space, name=f"Shelf {index}",
            interval_days=30, next_due=due) for index in range(2)]
    return space, rows


def dispatch(space, row):
    now, tz = timezone.now(), ZoneInfo("UTC")
    reminder = SimpleNamespace(subject=f"{row.pk}:{row.next_due}")
    message = discipline.build(space, reminder, now, tz)
    return discipline.dispatch(space, reminder, message, now, tz)


def skipped(space):
    return [row.meta["reason"] for row in AuditLog.objects.filter(makerspace=space, action="stocktake.schedule_skipped")]


def test_scheduled_stocktake_max_skips_next_and_records_why(settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, rows = world()
    dispatch(space, rows[0])
    assert StocktakeSession.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="stocktake.scheduled").count() == 1
    due = rows[1].next_due
    assert dispatch(space, rows[1]).scheduled is False
    rows[1].refresh_from_db()
    assert rows[1].next_due == due + timedelta(days=30)  # this occurrence is over; the next one is counted again
    assert skipped(space) == ["stocktake_sessions_monthly_quota_reached"]
    assert StocktakeSession.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="stocktake.scheduled").count() == 1
    # The original due-date replay creates nothing and records nothing more at capacity.
    dispatch(space, rows[0])
    assert StocktakeSession.objects.filter(makerspace=space).count() == 1
    assert len(skipped(space)) == 1


@pytest.mark.django_db(transaction=True)
def test_two_different_schedules_racing_for_last_monthly_slot_have_one_winner(settings):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    space, rows = world()
    assert race_creators(lambda index: dispatch(space, rows[index])) == [(201, "created"), (201, "created")]
    assert StocktakeSession.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="stocktake.scheduled").count() == 1
    assert skipped(space) == ["stocktake_sessions_monthly_quota_reached"]
    assert StocktakeSchedule.objects.filter(makerspace=space, next_due__gt=timezone.localdate()).count() == 2


def test_managers_are_told_once_until_the_schedule_runs_again(settings, monkeypatch):
    from apps.operations import scheduled_skip_notices

    settings.MANAGED_PLANS_ENABLED = False
    space, rows = world()
    told = []
    monkeypatch.setattr(scheduled_skip_notices, "notify_stocktake_skipped", lambda _space, row: told.append(row.pk))
    dispatch(space, rows[0])  # uses the only session of the month
    for _ in range(3):
        dispatch(space, rows[1])
        rows[1].refresh_from_db()
    assert told == [rows[1].pk] and len(skipped(space)) == 3
    space.resource_limit_overrides = {"stocktake_sessions_monthly": 2}
    space.save(update_fields=["resource_limit_overrides"])
    dispatch(space, rows[1])  # one session for the due date, not one for every skipped date
    rows[1].refresh_from_db()
    assert StocktakeSession.objects.filter(makerspace=space).count() == 2
    dispatch(space, rows[1])
    assert told == [rows[1].pk, rows[1].pk]
