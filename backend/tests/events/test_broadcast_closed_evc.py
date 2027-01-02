"""EVT-CITE: composing a broadcast draft over HTTP (`admin-event-broadcasts` POST) on a closed event.

The composer reads the campaign's own status, never `Event.status` (see `test_event_state_broadcasts_evtgc.py`), so a
completed and a cancelled event take a draft exactly like a published one: 201, one encrypted draft row owned by the
staff member and one `event.broadcast.created` audit row. The live proof is
`test_lane_d_broadcast_compose.py::test_compose_route_encrypts_draft_with_strict_reads` (decision 1172).
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.encryption.crypto import is_envelope
from apps.events.models import Event
from apps.events.models_broadcasts import EventBroadcast
from tests.encryption.conftest import enabled_encryption
from tests.events.collab_helpers import client_for
from tests.events.lane_d_helpers import fixture

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("status", ["completed", "cancelled"])
def test_a_draft_is_composed_on_a_closed_event(monkeypatch, status):
    with enabled_encryption(dual_read=False):
        space, actor, _user, event, _registration = fixture(monkeypatch)
        Event.objects.filter(pk=event.pk).update(status=status)
        response = client_for(actor).post(reverse("admin-event-broadcasts", args=[event.pk]),
                                          {"subject": "Closed notice", "body": "Thanks for coming", "statuses": ["registered"]},
                                          format="json")
        assert response.status_code == 201, response.data
        campaign = EventBroadcast.objects.get(pk=response.data["id"])
        assert (campaign.status, campaign.event_id, campaign.makerspace_id, campaign.created_by_id) == (
            "draft", event.pk, space.pk, actor.pk)
        stored = EventBroadcast.objects.filter(pk=campaign.pk).values_list("subject", "body").get()
        assert all(is_envelope(value) for value in stored)
        assert AuditLog.objects.filter(action="event.broadcast.created", makerspace=space).count() == 1
