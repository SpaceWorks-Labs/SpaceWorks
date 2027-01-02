"""EVT-GAP-B2 states cells for the collaboration routes: PUT collaborators, POST respond, POST remove, for events
and for series (decisions 1123, 1150, 1172).

Observed contract: inviting, answering and removing a partner read the host's authority, the invitation row and the
tenancy of the answering space, never the event's or series' own status, so a published, a cancelled and a completed
one all invite (row `invited`), accept (row `accepted`) and remove (204, row gone) with the same exact effect.
"""
import pytest
from django.urls import reverse
from apps.events.models import Event, EventCollaborator, EventSeries, EventSeriesCollaborator
from tests.events.collab_helpers import make_event
from tests.events.test_event_series_collaboration import client_for, make_manager, make_series, make_space

pytestmark = pytest.mark.django_db
STATES = ["published", "cancelled", "completed"]


def _world(kind, status):
    host, visitor = make_space(f"evtb2-host-{kind}-{status}"), make_space(f"evtb2-visitor-{kind}-{status}")
    host_client = client_for(make_manager(host, f"evtb2-hm-{kind}-{status}"))
    visitor_client = client_for(make_manager(visitor, f"evtb2-vm-{kind}-{status}"))
    if kind == "event":
        target = make_event(host)
        Event.objects.filter(pk=target.pk).update(status=status)
        return host_client, visitor_client, visitor, target, "admin-event-collaborators", EventCollaborator, \
            "admin-event-collaboration-respond", "admin-event-collaboration-remove"
    series, _occurrences = make_series(host, make_manager(host, f"evtb2-sm-{kind}-{status}"))
    EventSeries.objects.filter(pk=series.pk).update(status=status)
    return host_client, visitor_client, visitor, series, "admin-event-series-collaborators", EventSeriesCollaborator, \
        "admin-event-series-collaboration-respond", "admin-event-series-collaboration-remove"


@pytest.mark.parametrize("status", STATES)
@pytest.mark.parametrize("kind", ["event", "series"])
def test_a_partner_is_invited_accepts_and_is_removed_in_every_state(kind, status):
    host_client, visitor_client, visitor, target, collaborators, model, respond, remove = _world(kind, status)
    field = "event" if kind == "event" else "series"
    invited = host_client.put(reverse(collaborators, args=[target.pk]), {"slugs": [visitor.slug]}, format="json")
    assert invited.status_code == 200, invited.data
    row = model.objects.get(**{field: target, "makerspace": visitor})
    assert row.status == "invited"
    accepted = visitor_client.post(reverse(respond, args=[row.pk]), {"accept": True}, format="json")
    assert accepted.status_code == 200, accepted.data
    row.refresh_from_db()
    assert row.status == "accepted"
    removed = host_client.post(reverse(remove, args=[row.pk]), {}, format="json")
    assert removed.status_code == 204, getattr(removed, "data", None)
    assert not model.objects.filter(pk=row.pk).exists()
