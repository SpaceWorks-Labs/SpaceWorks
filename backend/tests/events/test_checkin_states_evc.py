"""EVT-CITE: the staff check-in resolve route and the venue-station PIN rotation route in each event state.

Neither reads `Event.status`: `EventCheckInResolveView` only needs check-in authority on the event and the token, and
`services_station.rotate` only needs the `events.offline_checkin` switch. A published, a completed and a cancelled event
therefore answer the same 200 with the same body, resolving changes nothing and rotating audits one
`event.station_pin_rotated` row naming the new version (decision 1172: states are observed and pinned exactly).
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import Event, EventCheckInEvent, EventRegistration
from tests.events.checkin_helpers import client_for, make_event, make_member, make_space, make_staff, register
from tests.events.test_event_checkin_station import enable_offline, station_settings  # noqa: F401  (autouse)

pytestmark = pytest.mark.django_db
STATES = ["published", "completed", "cancelled"]


def _world(slug, status):
    space = make_space(slug)
    enable_offline(space)
    event = make_event(space)
    member = make_member(space)
    registration = register(event, member)
    staff = make_staff(space)
    Event.objects.filter(pk=event.pk).update(status=status)
    return space, event, member, registration, staff


@pytest.mark.parametrize("status", STATES)
def test_a_check_in_token_resolves_in_every_event_state_and_changes_nothing(status):
    _space, event, member, registration, staff = _world("evc-resolve-" + status, status)
    response = client_for(staff).post(reverse("admin-event-check-in-resolve", kwargs={"pk": event.pk}),
                                      {"checkin_token": str(registration.checkin_token)}, format="json")
    assert response.status_code == 200, response.data
    assert (response.data["registration_id"], response.data["name"], response.data["status"]) == (
        registration.pk, member.display_name, EventRegistration.Status.REGISTERED)
    registration.refresh_from_db()
    assert registration.status == EventRegistration.Status.REGISTERED
    assert not EventCheckInEvent.objects.filter(registration=registration).exists()


@pytest.mark.parametrize("status", STATES)
def test_the_station_pin_rotates_in_every_event_state(status):
    _space, event, _member, _registration, staff = _world("evc-rotate-" + status, status)
    first = client_for(staff).post(reverse("admin-event-check-in-station-rotate", kwargs={"pk": event.pk}), {}, format="json")
    assert first.status_code == 200, first.data
    assert first["Cache-Control"] == "private, no-store"
    second = client_for(staff).post(reverse("admin-event-check-in-station-rotate", kwargs={"pk": event.pk}), {}, format="json")
    assert second.status_code == 200, second.data
    assert second.data["version"] == first.data["version"] + 1 and second.data["pin"] != first.data["pin"]
    rows = AuditLog.objects.filter(action="event.station_pin_rotated", target_id=str(event.pk)).order_by("pk")
    assert [row.meta for row in rows] == [{"event_id": event.pk, "station_version": first.data["version"]},
                                          {"event_id": event.pk, "station_version": second.data["version"]}]
