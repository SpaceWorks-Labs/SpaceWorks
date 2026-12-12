"""EVT-GAP-B2 states cells for the event card settings PUT and the door card scan, on a PUBLISHED, a COMPLETED and a CANCELLED
event (decisions 1123, 1150, 1172).

Contract:
* card settings (`id_cards_views_settings.EventCardSettingsView.put`) read the organiser's authority and the flag, never
  `Event.status`: every state saves `extras_visible_to_organizers` (200) with one `event_card.extras_access_changed` audit row;
* the door scan (`id_cards_views.EventCardScanView`) FINDS the registration in every state (200, `confirmable` true) but the
  check-in it can perform follows the attendance rule (`services_checkin`): a published and a completed event record the
  attendance, a CANCELLED one answers 409 `invalid_transition` and leaves the registration `registered`.
Live proofs: tests/l3_local/test_event_cards.py (settings and scan on a published event).
"""
import pytest

from apps.audit.models import AuditLog
from apps.card_designs import designs, resolution, tokens
from apps.events import id_cards
from apps.events.models import Event, EventCardSettings, EventIdCard, EventRegistration
from tests.l3_local.helpers import client, manager
from tests.l3_local.test_event_cards import _event, _registration

pytestmark = pytest.mark.django_db
STATES = ["published", "completed", "cancelled"]


@pytest.mark.parametrize("status", STATES)
def test_card_settings_save_in_every_event_state(status):
    space, event = _event("evtb2-cs-" + status)
    sm = manager(space)
    Event.objects.filter(pk=event.pk).update(status=status)
    response = client(sm).put(f"/api/v1/admin/events/{event.pk}/card-settings", {"extras_visible_to_organizers": True}, format="json")
    assert response.status_code == 200 and response.json()["extras_visible_to_organizers"] is True, response.content
    assert EventCardSettings.objects.get(event=event).extras_visible_to_organizers is True
    assert AuditLog.objects.filter(makerspace=space, action="event_card.extras_access_changed").count() == 1


@pytest.mark.parametrize("status", STATES)
def test_card_scan_finds_in_every_state_and_checks_in_unless_cancelled(status):
    space, event = _event("evtb2-scan-" + status)
    sm = manager(space)
    _user, registration = _registration(space, event)
    designs.publish(sm, resolution.get_or_create(space, "event_card", event=event)[0])
    id_cards.reconcile_event(event.pk)
    payload = tokens.url(tokens.live("event_card", EventIdCard.objects.get(registration=registration)).token)
    Event.objects.filter(pk=event.pk).update(status=status)
    url = f"/api/v1/admin/events/{event.pk}/check-in/card-scan"
    found = client(sm).post(url, {"payload": payload}, format="json")
    assert found.status_code == 200, found.content
    assert found.json() == {"checked_in": None, "registrations": [{
        "registration_id": registration.pk, "name": registration.name, "status": "registered", "confirmable": True}]}
    checked = client(sm).post(url, {"payload": payload, "check_in": True}, format="json")
    registration.refresh_from_db()
    if status == "cancelled":
        assert (checked.status_code, checked.json()["code"]) == (409, "invalid_transition"), checked.content
        assert registration.status == EventRegistration.Status.REGISTERED
    else:
        assert checked.status_code == 200 and checked.json()["checked_in"] == registration.pk, checked.content
        assert registration.status == EventRegistration.Status.ATTENDED
