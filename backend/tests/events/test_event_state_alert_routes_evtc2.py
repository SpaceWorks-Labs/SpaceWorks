"""EVT-GAP-C2: the mentor help alert room choice (PUT mentor-alert-routes) by event state (decision 1172).

`chat_alerts.set_routes` reads the makerspace's rooms and the `events.mentor_chat_alerts` switch, never `Event.status`, so a
published, a cancelled and a completed event replace the chosen rooms with the same exact row and audit effect. A room of
another makerspace is refused with a field error and changes nothing.
"""
import pytest

from apps.events.models_r2_l2 import MentorAlertRoute
from apps.integrations.models_destinations import NotificationDestination
from tests.events.route_helpers_cx11a_a3 import audit, send, staff_world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_alert_room_choice_is_replaced_in_every_event_state(status):
    space, client, _foreign, rows = staff_world(False)
    event = rows["event"]
    room = NotificationDestination.objects.create(makerspace=space, channel="telegram", label="EVTC2 mentors",
                                                  telegram_chat_id="-100")
    event.status = status
    event.save(update_fields=["status"])
    kwargs = {"pk": event.pk}
    chosen = send(client, "admin-mentor-alert-routes", kwargs, {"destination_ids": [room.pk]}, "put")
    assert response_pair(chosen) == (200, None), chosen.data
    assert chosen.data["destination_ids"] == [room.pk]
    assert list(MentorAlertRoute.objects.filter(event=event).values_list("destination_id", "created_by_id")) == [
        (room.pk, rows["role"].member_id)]
    cleared = send(client, "admin-mentor-alert-routes", kwargs, {"destination_ids": []}, "put")
    assert response_pair(cleared) == (200, None), cleared.data
    assert cleared.data["destination_ids"] == []
    assert not MentorAlertRoute.objects.filter(event=event).exists()
    assert audit(rows, "mentor.help_alert_routes_changed", event).count() == 2


def test_a_room_of_another_makerspace_is_refused_and_changes_nothing():
    space, client, _foreign, rows = staff_world(False)
    from tests.events.checkin_helpers import make_space
    stranger = NotificationDestination.objects.create(makerspace=make_space("evtc2-stranger"), channel="telegram",
                                                      label="Stranger", telegram_chat_id="-200")
    refused = send(client, "admin-mentor-alert-routes", {"pk": rows["event"].pk},
                   {"destination_ids": [stranger.pk]}, "put")
    assert response_pair(refused) == (400, None), refused.data
    assert set(refused.data) == {"destination_ids"}
    assert not MentorAlertRoute.objects.filter(event=rows["event"]).exists()
