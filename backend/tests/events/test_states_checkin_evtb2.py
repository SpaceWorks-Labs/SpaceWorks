"""EVT-GAP-B2 states cells for the check-in desk routes: staff offline-sync, the venue station session (start, clear),
the station sync, and the station disable (decisions 1123, 1150, 1172).

Contract (services_station.start_session, services_checkin_sync._process): check-in is allowed for a PUBLISHED and a
COMPLETED event and closed for a CANCELLED one.
* a cancelled event never starts a station session: 403 "Invalid station request." and a `station_pin_failed` audit row;
* a sync of a registration on a cancelled event answers the per-operation outcome `event_unavailable` (HTTP 200) and records no
  attendance, where a published and a completed event answer `applied` and record one `EventCheckInEvent`;
* clearing the station cookie reads only the cookie, so it answers 204 in every state;
* disabling the station (DELETE) is an admin write that reads no event status: it answers 200 `enabled: false` in every state.
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import Event, EventCheckInEvent
from tests.events.checkin_helpers import client_for, make_event, make_member, make_space, make_staff, register
from tests.events.test_event_checkin_station import (  # noqa: F401  (station_settings is autouse)
    STATION_HEADERS, enable_offline, rotate_station, start_station, station_settings, station_url,
)

pytestmark = pytest.mark.django_db
STATES = ["published", "completed", "cancelled"]


def _world(slug):
    space = make_space(slug)
    enable_offline(space)
    event = make_event(space)
    registration = register(event, make_member(space))
    return space, event, registration, make_staff(space)


def _set(event, status):
    Event.objects.filter(pk=event.pk).update(status=status)


def _operation(registration):
    return {"operation_id": str(uuid4()), "checkin_token": str(registration.checkin_token),
            "reported_occurred_at": (timezone.now() - timedelta(minutes=1)).isoformat()}


@pytest.mark.parametrize("status", STATES)
def test_staff_offline_sync_applies_unless_the_event_is_cancelled(status):
    _space, event, registration, staff = _world("evtb2-sync-" + status)
    client = client_for(staff)
    roster = client.get(reverse("admin-event-check-in-offline-roster", kwargs={"pk": event.pk}))
    assert roster.status_code == 200, roster.data
    _set(event, status)
    response = client.post(reverse("admin-event-check-in-offline-sync", kwargs={"pk": event.pk}),
                           {"lease_token": roster.data["lease_token"], "operations": [_operation(registration)]}, format="json")
    assert response.status_code == 200, response.data
    expected = "event_unavailable" if status == "cancelled" else "applied"
    assert response.data["results"][0]["outcome"] == expected
    assert EventCheckInEvent.objects.filter(registration=registration).count() == (0 if status == "cancelled" else 1)


@pytest.mark.parametrize("status", STATES)
def test_a_station_session_starts_unless_the_event_is_cancelled(status):
    _space, event, _registration, staff = _world("evtb2-session-" + status)
    payload = rotate_station(event, staff)
    _set(event, status)
    _station, response = start_station(payload)
    started = AuditLog.objects.filter(action="event.station_session_started").count()
    failed = AuditLog.objects.filter(action="event.station_pin_failed").count()
    if status == "cancelled":
        assert (response.status_code, response.data["code"], str(response.data["detail"])) == (
            403, "permission_denied", "Invalid station request."), response.data
        assert (started, failed) == (0, 1)
    else:
        assert response.status_code == 204 and (started, failed) == (1, 0)


@pytest.mark.parametrize("status", STATES)
def test_station_sync_and_session_clear_by_event_state(status):
    _space, event, registration, staff = _world("evtb2-station-" + status)
    payload = rotate_station(event, staff)
    station, started = start_station(payload)
    assert started.status_code == 204
    roster = station.get(station_url("event-check-in-station-roster", payload["public_token"]), **STATION_HEADERS)
    assert roster.status_code == 200, roster.data
    _set(event, status)
    sync = station.post(station_url("event-check-in-station-sync", payload["public_token"]),
                        {"lease_token": roster.data["lease_token"], "operations": [_operation(registration)]},
                        format="json", **STATION_HEADERS)
    assert sync.status_code == 200, sync.data
    assert sync.data["results"][0]["outcome"] == ("event_unavailable" if status == "cancelled" else "applied")
    assert EventCheckInEvent.objects.filter(registration=registration).count() == (0 if status == "cancelled" else 1)
    cleared = station.delete(station_url("event-check-in-station-session", payload["public_token"]), **STATION_HEADERS)
    assert cleared.status_code == 204 and cleared["Cache-Control"] == "private, no-store"


@pytest.mark.parametrize("status", STATES)
def test_the_station_is_disabled_in_every_event_state(status):
    _space, event, _registration, staff = _world("evtb2-disable-" + status)
    payload = rotate_station(event, staff)
    _set(event, status)
    disabled = client_for(staff).delete(reverse("admin-event-check-in-station", kwargs={"pk": event.pk}))
    assert disabled.status_code == 200, disabled.data
    assert (disabled.data["configured"], disabled.data["enabled"], disabled.data["version"]) == (True, False, payload["version"])
    assert AuditLog.objects.get(action="event.station_disabled").meta == {"event_id": event.pk, "station_version": payload["version"]}


@pytest.mark.parametrize("status", STATES)
def test_the_station_pin_is_revealed_after_step_up_in_every_event_state(status):
    _space, event, _registration, staff = _world("evtb2-reveal-" + status)
    staff.set_password("correct horse battery staple")
    staff.save(update_fields=["password"])
    payload = rotate_station(event, staff)
    _set(event, status)
    revealed = client_for(staff).post(reverse("admin-event-check-in-station-reveal", kwargs={"pk": event.pk}),
                                      {"current_password": "correct horse battery staple"}, format="json")
    assert revealed.status_code == 200 and revealed.data["pin"] == payload["pin"], revealed.data
    assert revealed["Cache-Control"] == "private, no-store"
    assert AuditLog.objects.get(action="event.station_pin_revealed").meta == {"event_id": event.pk, "station_version": payload["version"]}
