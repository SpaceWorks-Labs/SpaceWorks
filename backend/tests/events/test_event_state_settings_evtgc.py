"""EVT-GAP-C: the per-event participation switches in each event state (decision 1172).

`ParticipationSettingsView.patch` reads no event status: a published, a cancelled and a completed event all take the
switch, write one `event.participation_settings_updated` audit row naming exactly the changed key, and a repeat of
the same value changes nothing. Live proof of the permission rule: `l21a_local/test_api_surfaces.py`.
"""
import pytest
from django.apps import apps

from tests.events.route_support_cx11a_a4 import audit, exact, send
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
ROUTE = "events-programme-admin-participation-settings"


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_participation_switch_patch_applies_in_every_event_state(status):
    space, client, _foreign, rows = world(False)
    event = rows["event"]
    event.status = status
    event.save(update_fields=["status"])
    data = exact(send(client, ROUTE, {"pk": event.pk}, {"crew_signup_open": True}, "patch"))
    assert data["crew_signup_open"] is True
    settings = apps.get_model("events", "EventParticipationSettings").objects.get(event=event)
    assert settings.crew_signup_open is True
    log = audit(space, "event.participation_settings_updated", event)
    assert log.meta == {"event_id": event.pk, "changed": ["crew_signup_open"]}
    exact(send(client, ROUTE, {"pk": event.pk}, {"crew_signup_open": True}, "patch"))
    assert apps.get_model("audit", "AuditLog").objects.filter(
        makerspace=space, action="event.participation_settings_updated", target_id=str(event.pk)).count() == 2


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_hackathon_config_patch_applies_in_every_event_state_and_refuses_a_stale_version(status):
    from django.core.cache import cache
    from django.urls import reverse
    from tests.events.route_helpers_cx11a_a3 import command, model, staff_world
    from tests.modules.switch_matrix_object_helpers import response_pair

    def command_send(client, kwargs, body):
        cache.clear()
        headers = {"HTTP_IDEMPOTENCY_KEY": str(body["operation_id"])} if "operation_id" in body else {}
        return client.patch(reverse("events-programme-admin-hackathon", kwargs=kwargs), body, format="json", **headers)
    space, client, _foreign, rows = staff_world(False)
    event, config = rows["event"], rows["config"]
    event.status = status
    event.save(update_fields=["status"])
    kwargs = {"pk": event.pk}
    stale = command_send(client, kwargs, command(config.version + 5, rsvp_days=5))
    assert response_pair(stale) == (409, "stale_version"), stale.data
    response = command_send(client, kwargs, command(config.version, rsvp_days=5))
    assert response_pair(response) == (200, None), response.data
    config.refresh_from_db()
    assert (config.rsvp_days, config.version) == (5, 2)
