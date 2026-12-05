"""D15 (decision 626): recurring-series notices fire once per transition, to the right registrants, never on a refusal."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events import notifications, services_series, services_series_lifecycle, tasks
from apps.events.exceptions import EventInvalidTransition
from apps.events.models import Event, EventRegistration, EventSeries
from apps.integrations.models_contract import NotificationEnvelope
from tests.events.checkin_helpers import make_member, register
from tests.events.test_event_series import create_daily_series, make_manager, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_notifications]


@pytest.fixture
def spy(monkeypatch):
    calls = []
    record = lambda series, name, **kwargs: calls.append((series.pk, name))  # noqa: E731
    monkeypatch.setattr(services_series_lifecycle, "notify_series_lifecycle", record)
    monkeypatch.setattr(tasks, "notify_series_lifecycle", record)
    return calls


def test_publish_cancel_and_complete_notify_once_and_a_refused_transition_none(spy, monkeypatch):
    space = make_space("d15-series-flow")
    actor = make_manager(space, "d15-series-flow-manager")
    series, _ = create_daily_series(space, actor)
    services_series.publish_series(series, actor=actor)
    assert spy == [(series.pk, "series_published")]
    with pytest.raises(EventInvalidTransition):
        services_series.publish_series(series, actor=actor)
    assert spy == [(series.pk, "series_published")]
    services_series.cancel_series(series, actor=actor)
    assert spy == [(series.pk, "series_published"), (series.pk, "series_cancelled")]
    with pytest.raises(EventInvalidTransition):
        services_series.cancel_series(series, actor=actor)
    assert len(spy) == 2
    spy.clear()
    done, _ = create_daily_series(space, actor, title="Closing studio")
    EventSeries.objects.filter(pk=done.pk).update(status=EventSeries.Status.PUBLISHED)
    monkeypatch.setattr(services_series_lifecycle, "recurrence_exhausted", lambda *args, **kwargs: True)
    Event.objects.filter(series=done).update(status=Event.Status.PUBLISHED)
    with pytest.raises(EventInvalidTransition):  # an occurrence is still published
        services_series_lifecycle.complete_series(done, actor=actor)
    assert spy == []
    Event.objects.filter(series=done).update(status=Event.Status.CANCELLED)
    services_series_lifecycle.complete_series(done, actor=actor)
    assert spy == [(done.pk, "series_completed")]
    with pytest.raises(EventInvalidTransition):
        services_series_lifecycle.complete_series(done, actor=actor)
    assert spy == [(done.pk, "series_completed")]


def test_a_failed_extension_notifies_staff_of_that_series_only_and_a_healthy_one_none(spy, monkeypatch):
    space = make_space("d15-series-gen")
    actor = make_manager(space, "d15-series-gen-manager")
    broken, _ = create_daily_series(space, actor, title="Broken")
    healthy, _ = create_daily_series(space, actor, title="Healthy")
    EventSeries.objects.filter(pk__in=[broken.pk, healthy.pk]).update(status=EventSeries.Status.PUBLISHED)
    real = tasks._materialize_locked

    def materialize(series, **kwargs):
        if series.pk == broken.pk:
            raise RuntimeError("bad recurrence rule")
        return real(series, **kwargs)

    monkeypatch.setattr(tasks, "_materialize_locked", materialize)
    advanced = timezone.now() + timedelta(days=30)
    monkeypatch.setattr("apps.events.tasks.timezone.now", lambda: advanced)
    tasks.extend_published_series()
    assert [row for row in spy if row[1] == "series_generation_failed"] == [(broken.pk, "series_generation_failed")]


def series_recipients(name, told, silent, settings):
    settings.PII_ENCRYPTION_ENABLED = False
    slug = name.replace("_", "-")
    space = make_space(f"d15-{slug}")
    actor = make_manager(space, f"d15-{slug}-manager")
    series, created = create_daily_series(space, actor)
    members = {status: make_member(space, username=f"d15-{name}-{status}") for status in (*told, *silent)}
    for status, member in members.items():
        register(created[0], member, status=status)
    mine = NotificationEnvelope.objects.filter(event=name, audience="requester", source_kind="events.lifecycle")
    assert mine.count() == 0
    notifications.notify_series_lifecycle(series, name)
    assert sorted(mine.values_list("recipient_id", flat=True)) == sorted(members[status].pk for status in told)
    notifications.notify_series_lifecycle(series, name)  # a replay of the same state creates no second notice
    assert mine.count() == len(told)


def test_series_published_reaches_registered_waitlisted_and_pending_owners_only(settings):
    series_recipients("series_published", ("registered", "waitlisted", "pending_approval"), ("cancelled", "attended"), settings)
    assert "series_published" in notifications.envelopes.OWNER_FANOUT_STATUSES


def test_series_cancelled_reaches_registered_waitlisted_and_pending_owners_only(settings):
    series_recipients("series_cancelled", ("registered", "waitlisted", "pending_approval"), ("cancelled", "attended"), settings)
    assert "series_cancelled" in notifications.envelopes.OWNER_FANOUT_STATUSES


def test_series_completed_reaches_registered_and_attended_owners_only(settings):
    series_recipients("series_completed", ("registered", "attended"), ("waitlisted", "cancelled"), settings)
    assert "series_completed" in notifications.envelopes.OWNER_FANOUT_STATUSES
