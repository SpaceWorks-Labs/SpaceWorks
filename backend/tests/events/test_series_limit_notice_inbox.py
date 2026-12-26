"""A series a limit stops tells each manager once, in one inbox row that gives the reason."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events import tasks
from apps.events.models import EventSeries
from apps.makerspaces.models import Makerspace
from apps.notifications.models import NotificationInboxRow
from tests.events.test_event_series import create_daily_series, make_manager, make_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_notifications]


@pytest.mark.parametrize(("key", "code", "advice"), [
    ("events", "limit_reached", "Finish or cancel events"),
    ("events_monthly", "monthly_limit_reached", "It starts again on"),
])
def test_a_limit_gives_one_inbox_row_with_the_reason_and_no_second_on_the_next_pass(
        monkeypatch, settings, key, code, advice):
    settings.CELERY_TASK_ALWAYS_EAGER = True
    space = make_space(f"limit-notice-{code[:5]}")
    Makerspace.objects.filter(pk=space.pk).update(
        enabled_modules=sorted({*space.enabled_modules, "notifications"}))
    actor = make_manager(space, f"limit-manager-{code[:5]}")
    series, _ = create_daily_series(space, actor)
    EventSeries.objects.filter(pk=series.pk).update(status=EventSeries.Status.PUBLISHED)
    Makerspace.objects.filter(pk=space.pk).update(resource_limit_overrides={key: 0})
    later = timezone.now() + timedelta(days=30)  # new dates are due
    monkeypatch.setattr("apps.events.tasks.timezone.now", lambda: later)
    rows = NotificationInboxRow.objects.filter(makerspace=space, user=actor)
    rows.delete()

    tasks.extend_published_series()
    tasks.extend_published_series()

    series.refresh_from_db()
    assert series.last_generation_error_code == code
    assert [row.event for row in rows] == ["series_generation_failed"]
    assert advice in rows[0].summary
