"""EVT-GAP-D: the staff track create / edit commands on a live, cancelled and completed event.

Live proof at the service layer is `programme/judging/test_definition_workflow.py`; these drive the HTTP routes with the
valid command body. Decided contract (decision 1172, same boundary as the judging commands): `judging.boundary.mutation`
never reads `Event.status`, so a track can be created and edited on a closed event exactly as on a live one, each write
bumps the version once and writes its one `event.programme.definition_*` audit row.
"""
import pytest
from django.apps import apps

from tests.events.route_helpers_cx11a_a2 import audits, command, model, send
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_track_create_and_edit_apply_on_a_live_and_a_closed_event(status):
    space, client, _foreign, rows = world(False)
    event, track, actor = rows["event"], rows["track"], rows["role"].member
    event.status = status
    event.save(update_fields=["status"])
    created = send(client, "admin-tracks-list", {"pk": event.pk}, command(0, name="EVTGD hardware", capacity=20))
    assert response_pair(created) == (201, None), created.data
    row = model("HackathonTrack").objects.get(pk=created.data["id"], event=event)
    assert (row.name, row.capacity, row.version, created.data["version"]) == ("EVTGD hardware", 20, 1, 1)
    assert audits(space, actor, "event.programme.definition_created").filter(target_id=str(row.pk)).count() == 1
    before = track.version
    edited = send(client, "admin-tracks-detail", {"pk": event.pk, "track_id": track.pk},
                  command(before, description="EVTGD edited"), "patch")
    assert response_pair(edited) == (200, None), edited.data
    track.refresh_from_db()
    assert (track.description, track.version, edited.data["version"]) == ("EVTGD edited", before + 1, before + 1)
    assert audits(space, actor, "event.programme.definition_updated").filter(target_id=str(track.pk)).count() == 1
    stale = send(client, "admin-tracks-detail", {"pk": event.pk, "track_id": track.pk},
                 command(before, description="EVTGD stale"), "patch")
    assert response_pair(stale) == (409, "stale_version"), stale.data
    track.refresh_from_db()
    assert track.description == "EVTGD edited"


def test_an_unawarded_prize_is_edited_once_and_a_foreign_manager_sees_a_missing_event():
    space, client, foreign, rows = world(False)
    event, prize, actor = rows["event"], rows["prize"], rows["role"].member
    kwargs = {"pk": event.pk, "prize_id": prize.pk}
    before = prize.version
    edited = send(client, "admin-prizes-detail", kwargs, command(before, name="EVTGD renamed prize"), "patch")
    assert response_pair(edited) == (200, None), edited.data
    prize.refresh_from_db()
    assert (prize.name, prize.version, edited.data["version"]) == ("EVTGD renamed prize", before + 1, before + 1)
    assert audits(space, actor, "event.programme.definition_updated").filter(target_id=str(prize.pk)).count() == 1
    body = command(prize.version, name="EVTGD foreign")
    theirs = send(foreign, "admin-prizes-detail", kwargs, body, "patch")
    absent = send(foreign, "admin-prizes-detail", {"pk": event.pk + 100000, "prize_id": prize.pk}, body, "patch")
    assert (theirs.status_code, theirs.data) == (absent.status_code, absent.data) and theirs.status_code == 404
    prize.refresh_from_db()
    assert prize.name == "EVTGD renamed prize"
