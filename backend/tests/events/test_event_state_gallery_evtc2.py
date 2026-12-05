"""EVT-GAP-C2: the initial gallery publish by event state (published, cancelled, completed), exact effects (decision 1172).

Amend, correct-result and hide are covered in `test_event_state_gallery_evtgc.py`. The publish command reads the publication, the consent and
the frozen snapshot, never `Event.status`, so a cancelled or completed event keeps the same audited effect (decision 1172).
"""
import pytest

from tests.events.route_helpers_cx11a_a2 import audits, command, model, send, staff_world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STATES = ["published", "cancelled", "completed"]


def _close(event, status):
    event.status = status
    event.save(update_fields=["status"])


@pytest.mark.parametrize("status", STATES)
def test_gallery_publish_applies_in_every_event_state(status):
    space, client, _foreign, rows = staff_world(False)
    event, actor = rows["event"], rows["role"].member
    _close(event, status)
    response = send(client, "admin-gallery-publish", {"pk": event.pk},
                    command(0, snapshot_ids=[rows["snapshot"].pk]))
    assert response_pair(response) == (200, None), response.data
    publication = model("GalleryPublication").objects.get(event=event)
    assert (publication.published_by_id, publication.entries.count()) == (actor.pk, 1)
    assert publication.entries.get().snapshot_id == rows["snapshot"].pk
    assert audits(space, actor, "event.programme.gallery_published").count() == 1
