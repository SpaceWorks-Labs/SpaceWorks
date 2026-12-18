"""EVT-GAP-C2: the staff help raise, comment and reopen commands by event state (decision 1172).

Existing requests accept mentor comments and reopen before their expiry. A new request requires a published event.
After the event has ended, comment and reopen refuse with 409 `help_expired` and change nothing.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests.events.route_helpers_cx11a_a3 import audit, command, model, send, staff_world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
LIVE = ["published", "cancelled"]


def _world(status):
    space, client, _foreign, rows = staff_world(False)
    event, help_, role = rows["event"], rows["help"], rows["role"]
    rows["team"].state = "locked"
    rows["team"].save(update_fields=["state"])
    application = model("HackathonApplication").objects.get(event=event, member=rows["membership"].user)
    application.state, application.registration = "confirmed", rows["registration"]
    application.save(update_fields=["state", "registration"])
    now = timezone.now()
    event.starts_at, event.ends_at, event.status = now - timedelta(minutes=30), now + timedelta(hours=2), status
    event.save(update_fields=["starts_at", "ends_at", "status"])
    role.availability = [{"starts_at": event.starts_at.isoformat(), "ends_at": event.ends_at.isoformat()}]
    role.save(update_fields=["availability"])
    help_.expires_at, help_.state = now + timedelta(hours=1), "open"
    help_.save(update_fields=["expires_at", "state"])
    return space, client, rows, event, help_, role


def _end(event):
    now = timezone.now()
    event.starts_at, event.ends_at = now - timedelta(hours=3), now - timedelta(hours=1)
    event.save(update_fields=["starts_at", "ends_at"])


@pytest.mark.parametrize("status", LIVE)
def test_staff_raise_comment_and_reopen_apply_until_the_event_ends(status):
    _space, client, rows, event, help_, role = _world(status)
    kwargs = {"pk": event.pk, "help_id": help_.pk}
    commented = send(client, "admin-help-comments", kwargs, command(help_.version, body="EVTC2 mentor answer"))
    assert response_pair(commented) == (201, None), commented.data
    help_.refresh_from_db()
    assert list(help_.comments.values_list("author_id", "origin", "body")) == [(role.member_id, "mentor", "EVTC2 mentor answer")]
    assert help_.version == 2
    help_.state = "resolved"
    help_.save(update_fields=["state"])
    reopened = send(client, "admin-help-reopen", kwargs, command(help_.version, reason="EVTC2 needs another visit"))
    assert response_pair(reopened) == (200, None), reopened.data
    help_.refresh_from_db()
    assert (help_.state, help_.version) == ("open", 3)
    assert list(help_.actions.values_list("actor_id", "kind", "note")) == [
        (role.member_id, "reopen", "EVTC2 needs another visit")]
    help_.state = "cancelled"
    help_.save(update_fields=["state"])
    raised = send(client, "admin-help-collection", {"pk": event.pk},
                  command(0, team_id=rows["team"].pk, type_key=rows["help_type"].key, summary="EVTC2 mentor raised"))
    assert audit(rows, "event.programme.help.comment", help_.comments.get()).count() == 1
    assert audit(rows, "event.programme.help.reopen", help_).count() == 1
    if status == "cancelled":
        assert response_pair(raised) == (409, "event_help_unavailable"), raised.data
        assert list(model("EventHelpRequest").objects.filter(event=event).values_list("pk", flat=True)) == [help_.pk]
    else:
        assert response_pair(raised) == (201, None), raised.data
        created = model("EventHelpRequest").objects.get(pk=raised.data["id"])
        assert (created.origin, created.team_id, created.raised_by_role_assignment_id, created.state) == (
            "mentor", rows["team"].pk, role.pk, "open")
        assert audit(rows, "event.programme.help.raise_mentor", created).count() == 1


@pytest.mark.parametrize("name", ["comments", "reopen"])
def test_staff_comment_and_reopen_are_refused_help_expired_once_the_event_has_ended(name):
    _space, client, _rows, event, help_, _role = _world("completed")
    if name == "reopen":
        help_.state = "resolved"
        help_.save(update_fields=["state"])
    _end(event)
    body = command(help_.version, body="EVTC2 too late") if name == "comments" else command(
        help_.version, reason="EVTC2 too late")
    refused = send(client, "admin-help-" + name, {"pk": event.pk, "help_id": help_.pk}, body)
    assert response_pair(refused) == (409, "help_expired"), refused.data
    help_.refresh_from_db()
    assert (help_.version, help_.state) == (1, "open" if name == "comments" else "resolved")
    assert not help_.comments.exists() and not help_.actions.exists()
