"""590: a team receipt replays its frozen response after standing or live rows change."""
from uuid import uuid4

import pytest

from apps.events.models import EventCommandReceipt
from tests.events.checkin_helpers import make_member
from tests.events.programme.mentoring.helpers import led_team
from tests.events.route_helpers_cx11a_a3 import command, model, send, staff_world
from tests.events.test_team_routes_cx11a_a3 import confirmed
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cancel", [False, True], ids=["leave", "cancel"])
def test_team_receipt_replays_after_live_version_changes_but_never_authorizes_new_intent(native, cancel):
    space, _, _, rows = staff_world(native)
    event = rows["event"]
    actor = make_member(space, username="r41-team-owner")
    team = led_team(event, actor, "R41 replay team")
    confirmed(event, actor)
    body = command(team.version, **({"reason_code": "team_disbanded"} if cancel else {}))
    kwargs = {"makerspace_id": space.pk, "pk": event.pk, "team_id": team.pk}
    route = "member-team-cancel" if cancel else "member-teams-leave"
    client = member_client(actor, native)
    first = send(client, route, kwargs, body)
    assert response_pair(first) == (200, None), first.data
    assert first.data == {"id": team.pk, "event_id": event.pk, "version": 2,
                          "state": "disbanded", "allowed_actions": []}
    model("HackathonTeam").objects.filter(pk=team.pk).update(version=13)
    before = domain_snapshot()
    with no_writes(http=True):
        replay = send(client, route, kwargs, body)
    assert (replay.status_code, replay.data) == (200, first.data)
    with no_writes(http=True):
        changed = send(client, route, kwargs, {**body, "expected_version": 13})
    assert response_pair(changed) == (409, "idempotency_conflict"), changed.data
    with no_writes(http=True):
        fresh = send(client, route, kwargs, {**body, "operation_id": str(uuid4()), "expected_version": 13})
    assert response_pair(fresh) == (404, "not_found"), fresh.data
    assert EventCommandReceipt.objects.filter(event=event, actor=actor).count() == 1
    assert domain_snapshot() == before
