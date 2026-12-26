"""EVT-GAP-C: the staff help-queue commands (claim, assign, renew, release, resolve) by event state.

The queue is clock-enforced (`mentoring/help_expiry.py::require_live`): a request's deadline is
`min(event.ends_at, expires_at)`, so a live event takes every command with the exact row effect, a CANCELLED event that has
not ended still takes them (the queue never reads `Event.status`), and an ENDED event refuses every one with 409
`help_expired` and leaves the row untouched (decision 1172).
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests.events.route_helpers_cx11a_a3 import audit, command, model, send, staff_world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def _world(state="published"):
    space, client, _foreign, rows = staff_world(False)
    event, help_, role = rows["event"], rows["help"], rows["role"]
    rows["team"].state = "locked"
    rows["team"].save(update_fields=["state"])
    application = model("HackathonApplication").objects.get(event=event, member=rows["membership"].user)
    application.state, application.registration = "confirmed", rows["registration"]
    application.save(update_fields=["state", "registration"])
    role.availability = [{"starts_at": event.starts_at.isoformat(), "ends_at": event.ends_at.isoformat()}]
    role.save(update_fields=["availability"])
    now = timezone.now()
    # The event is running now so the mentor is on shift; the request has an hour left.
    event.starts_at, event.ends_at = now - timedelta(minutes=30), now + timedelta(hours=2)
    event.save(update_fields=["starts_at", "ends_at"])
    role.availability = [{"starts_at": event.starts_at.isoformat(), "ends_at": event.ends_at.isoformat()}]
    role.save(update_fields=["availability"])
    # The mentor profile holds its own copy of the windows, which must lie inside the moved event.
    model("MentorProfile").objects.filter(assignment=role).update(availability=role.availability)
    help_.expires_at, help_.state = now + timedelta(hours=1), "open"
    help_.save(update_fields=["expires_at", "state"])
    return space, client, rows, event, help_, role


def _end(event):
    now = timezone.now()
    event.starts_at, event.ends_at = now - timedelta(hours=3), now - timedelta(hours=1)
    event.save(update_fields=["starts_at", "ends_at"])


@pytest.mark.parametrize("status", ["published", "cancelled"])
def test_claim_renew_release_assign_and_resolve_apply_until_the_event_ends(status):
    space, client, rows, event, help_, role = _world()
    event.status = status
    event.save(update_fields=["status"])
    kwargs = {"pk": event.pk, "help_id": help_.pk}

    def call(name, **body):
        help_.refresh_from_db()
        response = send(client, "admin-help-" + name, kwargs, command(help_.version, **body))
        assert response_pair(response) == (200, None), (name, response.data)
        help_.refresh_from_db()
        return response

    call("claim")
    assert (help_.state, help_.claimed_by_id, help_.claim_generation) == ("claimed", role.pk, 1)
    claim_uuid, expires = help_.claim_uuid, help_.claim_expires_at
    call("renew", claim_uuid=str(claim_uuid), claim_generation=1)
    assert (help_.state, help_.claim_uuid, help_.claim_expires_at >= expires) == ("claimed", claim_uuid, True)
    call("release")
    assert (help_.state, help_.claimed_by_id, help_.claim_expires_at) == ("open", None, None)
    call("assign", mentor_assignment_id=role.pk, reason="EVTGC desk assigned the mentor")
    assert (help_.state, help_.claimed_by_id) == ("claimed", role.pk)
    call("resolve", resolution_note="EVTGC solved at the desk")
    assert (help_.state, help_.claimed_by_id) == ("resolved", None)
    assert help_.resolved_at is not None


@pytest.mark.parametrize("name", ["claim", "assign", "renew", "release", "resolve"])
def test_help_commands_are_refused_help_expired_once_the_event_has_ended(name):
    space, client, rows, event, help_, role = _world()
    _end(event)
    body = {"claim": {}, "assign": {"mentor_assignment_id": role.pk, "reason": "EVTGC late assignment"},
            "renew": {"claim_uuid": "00000000-0000-4000-8000-000000000001", "claim_generation": 1},
            "release": {}, "resolve": {"resolution_note": "EVTGC too late"}}[name]
    response = send(client, "admin-help-" + name, {"pk": event.pk, "help_id": help_.pk}, command(help_.version, **body))
    assert response_pair(response) == (409, "help_expired"), response.data
    help_.refresh_from_db()
    assert (help_.state, help_.claimed_by_id, help_.version) == ("open", None, 1)


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_mentor_team_assignment_activate_and_end_apply_in_every_event_state(status):
    space, client, rows, event, help_, role = _world()
    event.status = status
    event.save(update_fields=["status"])
    mapping = rows["mentor_assignment"]
    kwargs = {"pk": event.pk, "assignment_id": mapping.pk}
    activated = send(client, "admin-mentor-assignments-activate", kwargs, command(mapping.version))
    assert response_pair(activated) == (200, None), activated.data
    mapping.refresh_from_db()
    assert (mapping.state, mapping.version) == ("active", 2)
    ended = send(client, "admin-mentor-assignments-end", kwargs, command(mapping.version))
    assert response_pair(ended) == (200, None), ended.data
    mapping.refresh_from_db()
    assert (mapping.state, mapping.version) == ("ended", 3)
    assert mapping.ended_at is not None
    again = send(client, "admin-mentor-assignments-end", kwargs, command(mapping.version))
    assert response_pair(again) == (409, "invalid_transition"), again.data
