"""EVT-GAP-C2: the mentor round team visit commands (claim, heartbeat, release, submit) and nominations by event state.

`round_workflow.visit` reads the round's state and window, the team's eligibility and the lease, never `Event.status`, so a
published, a cancelled and a completed event that is still inside the round window answer identically with the exact lease
row, checkin row, nomination row and audit effect (decision 1172). Live probes elsewhere only reach the 400 `invalid_input`
refusal; this is the first test that drives the visit to its effect.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests.events.route_helpers_cx11a_a3 import command, model, send, staff_world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STATES = ["published", "cancelled", "completed"]


def _world(status):
    space, client, _foreign, rows = staff_world(False)
    event, role, team, round_ = rows["event"], rows["role"], rows["team"], rows["mentor_round"]
    now = timezone.now()
    team.state = "locked"
    team.save(update_fields=["state"])
    application = model("HackathonApplication").objects.get(event=event, member=rows["membership"].user)
    application.state, application.registration = "confirmed", rows["registration"]
    application.save(update_fields=["state", "registration"])
    event.starts_at, event.ends_at, event.status = now - timedelta(minutes=30), now + timedelta(hours=2), status
    event.save(update_fields=["starts_at", "ends_at", "status"])
    role.availability = [{"starts_at": event.starts_at.isoformat(), "ends_at": event.ends_at.isoformat()}]
    role.save(update_fields=["availability"])
    round_.opens_at, round_.closes_at, round_.state = now - timedelta(minutes=10), now + timedelta(hours=1), "live"
    round_.save(update_fields=["opens_at", "closes_at", "state"])
    return space, client, rows, event, role, team, round_


def _visit(client, event, round_, team, name, body):
    kwargs = {"pk": event.pk, "round_id": round_.pk, "team_id": team.pk}
    return send(client, "admin-mentor-rounds-teams-" + name, kwargs, body)


@pytest.mark.parametrize("status", STATES)
def test_claim_heartbeat_and_release_apply_in_every_event_state(status):
    _space, client, _rows, event, role, team, round_ = _world(status)
    claimed = _visit(client, event, round_, team, "claim", command(round_.version))
    assert response_pair(claimed) == (200, None), claimed.data
    lease = model("MentorRoundLock").objects.get(round=round_, team_id=team.pk)
    assert (lease.mentor_id, lease.generation, str(lease.lease_uuid)) == (role.pk, 1, str(claimed.data["lease_uuid"]))
    assert claimed.data["state"] == "active"
    held = {"lease_uuid": str(lease.lease_uuid), "generation": 1}
    beat = _visit(client, event, round_, team, "heartbeat", command(lease.version, **held))
    assert response_pair(beat) == (200, None), beat.data
    lease.refresh_from_db()
    assert (lease.version, lease.generation, beat.data["state"]) == (2, 1, "active")
    released = _visit(client, event, round_, team, "release", command(lease.version, **held))
    assert response_pair(released) == (200, None), released.data
    lease.refresh_from_db()
    assert (released.data["state"], lease.expires_at <= timezone.now()) == ("expired", True)
    assert not model("MentorRoundCheckin").objects.filter(round=round_).exists()


@pytest.mark.parametrize("status", STATES)
def test_submit_then_nominate_apply_in_every_event_state(status):
    _space, client, _rows, event, role, team, round_ = _world(status)
    claimed = _visit(client, event, round_, team, "claim", command(round_.version))
    assert response_pair(claimed) == (200, None), claimed.data
    lease = model("MentorRoundLock").objects.get(round=round_, team_id=team.pk)
    submitted = _visit(client, event, round_, team, "submit", command(
        lease.version, lease_uuid=str(lease.lease_uuid), generation=lease.generation, answers={}))
    assert response_pair(submitted) == (201, None), submitted.data
    checkin = model("MentorRoundCheckin").objects.get(round=round_, team_id=team.pk)
    assert (checkin.mentor_id, checkin.away, checkin.submitted_at is not None) == (role.pk, False, True)
    assert not model("MentorNomination").objects.filter(round=round_).exists()
    round_.refresh_from_db()
    nominated = send(client, "admin-mentor-rounds-nominations", {"pk": event.pk, "round_id": round_.pk},
                     command(round_.version, team_id=team.pk))
    assert response_pair(nominated) == (201, None), nominated.data
    assert nominated.data["state"] == "recorded"
    nomination = model("MentorNomination").objects.get(round=round_, team_id=team.pk)
    assert nomination.mentor_id == role.pk
    again = send(client, "admin-mentor-rounds-nominations", {"pk": event.pk, "round_id": round_.pk},
                 command(round_.version, team_id=team.pk))
    assert response_pair(again) == (409, "already_nominated"), again.data
    assert model("MentorNomination").objects.filter(round=round_).count() == 1


@pytest.mark.parametrize("status", STATES)
def test_a_claim_is_refused_round_closed_once_the_round_window_has_passed(status):
    _space, client, _rows, event, _role, team, round_ = _world(status)
    round_.closes_at = timezone.now() - timedelta(minutes=1)
    round_.save(update_fields=["closes_at"])
    refused = _visit(client, event, round_, team, "claim", command(round_.version))
    assert response_pair(refused) == (409, "round_closed"), refused.data
    assert not model("MentorRoundLock").objects.filter(round=round_).exists()
