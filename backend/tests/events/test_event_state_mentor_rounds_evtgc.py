"""EVT-GAP-C: staff mentor-round commands (create, edit, open, close, skip) in each event state.

`round_management.save` and `round_workflow.transition` read the round's own state and its window, never `Event.status`,
so a published, a cancelled and a completed event (still inside its window) answer identically with the exact row
effect (decision 1172). A started round can no longer change (409 `round_locked`).
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests.events.route_helpers_cx11a_a3 import command, model, send, staff_world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_round_create_edit_open_close_and_skip_apply_in_every_event_state(status):
    space, client, _foreign, rows = staff_world(False)
    event = rows["event"]
    now = timezone.now()
    event.starts_at, event.ends_at, event.status = now - timedelta(minutes=30), now + timedelta(hours=2), status
    event.save(update_fields=["starts_at", "ends_at", "status"])
    kwargs = {"pk": event.pk}
    window = {"opens_at": (now - timedelta(minutes=10)).isoformat(), "closes_at": (now + timedelta(hours=1)).isoformat()}
    created = send(client, "admin-mentor-rounds-list", kwargs, command(0, index=2, key="evtgc-round", label="EVTGC round", **window))
    assert response_pair(created) == (201, None), created.data
    round_ = model("MentorRound").objects.get(pk=created.data["id"], event=event)
    assert (round_.state, round_.version, round_.label) == ("draft", 1, "EVTGC round")
    detail = {"pk": event.pk, "round_id": round_.pk}
    edited = send(client, "admin-mentor-rounds-detail", detail, command(1, label="EVTGC edited round"), "patch")
    assert response_pair(edited) == (200, None), edited.data
    round_.refresh_from_db()
    assert (round_.label, round_.version) == ("EVTGC edited round", 2)
    opened = send(client, "admin-mentor-rounds-open", detail, command(2))
    assert response_pair(opened) == (200, None), opened.data
    round_.refresh_from_db()
    assert (round_.state, round_.version) == ("live", 3)
    locked = send(client, "admin-mentor-rounds-detail", detail, command(3, label="EVTGC too late"), "patch")
    assert response_pair(locked) == (409, "round_locked"), locked.data
    closed = send(client, "admin-mentor-rounds-close", detail, command(3))
    assert response_pair(closed) == (200, None), closed.data
    round_.refresh_from_db()
    assert (round_.state, round_.version) == ("closed", 4)
    other = rows["mentor_round"]  # the world's draft round skips without ever opening
    skipped = send(client, "admin-mentor-rounds-skip", {"pk": event.pk, "round_id": other.pk}, command(other.version))
    assert response_pair(skipped) == (200, None), skipped.data
    other.refresh_from_db()
    assert other.state == "skipped"
