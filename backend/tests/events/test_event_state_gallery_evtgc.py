"""EVT-GAP-C: staff gallery commands (amend, correct result, hide entry) by event state (decision 1172).

Live proof: `test_gallery_routes_cx11a_a2.py`. The staff gallery commands read the publication and entry rows; a published, a
cancelled and a completed event take the same exact amendment, reason and audit row.
"""
import pytest

from tests.events.route_helpers_cx11a_a2 import audits, command, model, send, staff_world
from tests.events.test_gallery_routes_cx11a_a2 import gallery
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
@pytest.mark.parametrize("operation", ["amend", "correct-result", "entries-hide"])
def test_gallery_staff_commands_apply_in_every_event_state(operation, status):
    space, client, _foreign, rows = staff_world(False)
    publication, entry, _consent, result = gallery(rows)
    event = rows["event"]
    event.status = status
    event.save(update_fields=["status"])
    kwargs = {"pk": event.pk}
    body = command(reason="EVTGC explicit publication decision")
    if operation == "amend":
        body["snapshot_id"] = rows["snapshot"].pk
    elif operation == "correct-result":
        body["result_revision_id"] = result.pk
    else:
        kwargs["entry_id"] = entry.pk
        body["hidden"] = True
    response = send(client, "admin-gallery-" + operation, kwargs, body)
    assert response_pair(response) == (200, None), response.data
    action = {"amend": "gallery_amended", "correct-result": "gallery_result_corrected",
              "entries-hide": "gallery_entry_hidden"}[operation]
    assert audits(space, rows["role"].member, "event.programme." + action).count() == 1
    entry.refresh_from_db()
    publication.refresh_from_db()
    if operation == "entries-hide":
        assert (entry.version, entry.hidden_reason.body) == (2, "EVTGC explicit publication decision")
    else:
        assert publication.version == 2
        change = model("GalleryAmendment").objects.get(publication=publication)
        assert (change.revision, change.actor_id) == (2, rows["role"].member_id)
