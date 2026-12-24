"""EVT-GAP-B states cells for the event and series lifecycle routes (decisions 1123, 1150).

Every (route, state) answers either the allowed transition or the exact typed 409 `invalid_transition`
(observed in evtgb-1 and read from `services_lifecycle._transition` / `services_series`).
"""
from datetime import time

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.events.models import Event, EventSeries
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff
from tests.events.ticketing_helpers import open_event

pytestmark = pytest.mark.django_db
STATES = ("draft", "published", "completed", "cancelled")
EVENT_OK = {("publish", "draft"): "published", ("complete", "published"): "completed", ("cancel", "published"): "cancelled"}
SERIES_OK = {("publish", "draft"): "published", ("cancel", "published"): "cancelled"}
SERIES_CODES = {"publish": "Only draft series can be published.", "cancel": "Only a published series can be cancelled.",
                "complete": "Only a published series can be completed."}


def _event_detail(action, status):
    if action == "publish":
        return "Only draft events can be published."
    target = {"complete": "completed", "cancel": "cancelled"}[action]
    return f"Cannot transition event from {status} to {target}."


@pytest.mark.parametrize("status", STATES)
@pytest.mark.parametrize("action", ["publish", "complete", "cancel"])
def test_event_lifecycle_action_in_every_state(status, action):
    space = l6_space(f"evtgb-lc-{status}-{action}")
    c = client_for(make_staff(space))
    event = open_event(space)
    Event.objects.filter(pk=event.pk).update(status=status)
    response = c.post(reverse(f"admin-event-{action}", args=[event.pk]), {}, format="json")
    event.refresh_from_db()
    if (action, status) in EVENT_OK:
        assert response.status_code == 200 and event.status == EVENT_OK[(action, status)]
    else:
        assert (response.status_code, response.data) == (409, {"detail": _event_detail(action, status), "code": "invalid_transition"})
        assert event.status == status


@pytest.mark.parametrize("status", STATES)
@pytest.mark.parametrize("action", ["publish", "complete", "cancel"])
def test_series_lifecycle_action_in_every_state(status, action):
    space = l6_space(f"evtgb-sl-{status}-{action}")
    c = client_for(make_staff(space))
    series = EventSeries.objects.create(
        makerspace=space, title="S", recurrence_timezone="UTC", dtstart_local_date=timezone.now().date(),
        dtstart_local_time=time(10), recurrence_rule="FREQ=WEEKLY;COUNT=2", duration_minutes=60, status=status)
    response = c.post(reverse(f"admin-event-series-{action}", args=[series.pk]), {}, format="json")
    series.refresh_from_db()
    if (action, status) in SERIES_OK:
        assert response.status_code == 200 and series.status == SERIES_OK[(action, status)]
    else:
        detail = SERIES_CODES[action]
        if (action, status) == ("complete", "published"):
            detail = "This series can still create new dates. Set an end first."  # COUNT=2 and no occurrence has ended
        assert (response.status_code, response.data) == (409, {"detail": detail, "code": "invalid_transition"})
        assert series.status == status


@pytest.mark.parametrize("status", ["published", "completed", "cancelled"])
def test_series_extend_in_every_state(status):
    space = l6_space(f"evtgb-ext-{status}")
    c = client_for(make_staff(space))
    series = EventSeries.objects.create(
        makerspace=space, title="S", recurrence_timezone="UTC", dtstart_local_date=timezone.now().date(),
        dtstart_local_time=time(10), recurrence_rule="FREQ=WEEKLY;COUNT=2", duration_minutes=60, status=status)
    response = c.post(reverse("admin-event-series-extend", args=[series.pk]), {}, format="json")
    series.refresh_from_db()
    if status == "published":
        assert response.status_code == 200 and series.status == "published"
    else:
        assert (response.status_code, response.data) == (409, {"detail": "Terminal series cannot be extended.", "code": "invalid_transition"})
        assert series.status == status

@pytest.mark.parametrize("action, status", [("publish", "completed"), ("cancel", "draft"), ("complete", "draft"), ("complete", "published")])
def test_series_refusals_are_translated(monkeypatch, action, status):
    """screens-01a-r2 F8: each refusal goes through the catalogue, so a German reader gets German words."""
    from apps.events import services_series_lifecycle

    monkeypatch.setattr(services_series_lifecycle, "gettext", lambda text: f"[de] {text}")
    space = l6_space(f"evtgb-de-{action}-{status}")
    series = EventSeries.objects.create(
        makerspace=space, title="S", recurrence_timezone="UTC", dtstart_local_date=timezone.now().date(),
        dtstart_local_time=time(10), recurrence_rule="FREQ=WEEKLY;COUNT=2", duration_minutes=60, status=status)
    response = client_for(make_staff(space)).post(reverse(f"admin-event-series-{action}", args=[series.pk]), {}, format="json")
    assert response.status_code == 409 and response.data["detail"].startswith("[de] ")
