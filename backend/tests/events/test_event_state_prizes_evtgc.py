"""EVT-GAP-C: prize definitions, People's Choice settings and sponsor winner proposals by event state (decision 1172).

Prize definitions and the People's Choice settings go through `judging.boundary.mutation`, which never reads `Event.status`,
so a published, a cancelled and a completed event take the same exact edit. A sponsor proposal is authorized by a
role-derived grant, which lapses with a cancelled or completed event.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from tests.events.route_helpers_cx11a_a2 import audits, command, model, send, staff_world
from tests.events.test_peoples_choice_routes_cx11a_a2 import pc_world
from tests.events.test_sponsor_routes_cx11a_a2 import sponsor_world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STATES = ["published", "cancelled", "completed"]


def _set(event, status):
    event.status = status
    event.save(update_fields=["status"])


@pytest.mark.parametrize("status", STATES)
def test_prize_create_applies_in_every_event_state(status):
    space, client, _foreign, rows = staff_world(False)
    event = rows["event"]
    _set(event, status)
    response = send(client, "admin-prizes-list", {"pk": event.pk},
                    command(0, name="EVTGC prize", kind="item", value_text="EVTGC kit"))
    assert response_pair(response) == (201, None), response.data
    prize = model("HackathonPrize").objects.get(event=event, name="EVTGC prize")
    assert (prize.kind, prize.value_text, prize.version) == ("item", "EVTGC kit", 1)
    again = send(client, "admin-prizes-list", {"pk": event.pk}, command(3, name="EVTGC second prize"))
    assert response_pair(again) == (409, "invalid_transition"), again.data  # a new definition needs expected_version 0
    assert not model("HackathonPrize").objects.filter(event=event, name="EVTGC second prize").exists()


@pytest.mark.parametrize("status", STATES)
def test_peoples_choice_settings_patch_applies_in_every_event_state(status):
    space, client, _foreign, rows, config, _vote, _entry, _standing = pc_world(False)
    event = rows["event"]
    _set(event, status)
    closes = timezone.now() + timedelta(hours=5)
    response = send(client, "admin-peoples-choice", {"pk": event.pk},
                    command(config.version, closes_at=closes.isoformat()), "patch")
    assert response_pair(response) == (200, None), response.data
    config.refresh_from_db()
    assert (config.version, config.closes_at) == (2, closes)
    assert audits(space, rows["role"].member, "event.peoples_choice.updated").count() == 1
    stale = send(client, "admin-peoples-choice", {"pk": event.pk}, command(config.version + 4, enabled=False), "patch")
    assert response_pair(stale) == (409, "stale_version"), stale.data


@pytest.mark.parametrize("status", STATES)
def test_sponsor_winner_proposal_follows_the_role_derived_grant(status):
    space, client, _foreign, rows = staff_world(False)
    sponsor_world(rows)
    event = rows["event"]
    _set(event, status)
    kwargs = {"pk": event.pk, "sponsor_id": model("EventSponsor").objects.get(event=event).pk,
              "prize_id": rows["prize"].pk}
    response = send(client, "admin-sponsors-prizes-propose", kwargs, command(snapshot_id=rows["snapshot"].pk))
    if status == "published":
        assert response_pair(response) == (201, None), response.data
        assert model("SponsorWinnerProposal").objects.filter(event=event).count() == 1
        assert audits(space, rows["role"].member, "event.programme.sponsor_winner_proposed").count() == 1
    else:
        assert response_pair(response) == (404, "not_found"), response.data
        assert not model("SponsorWinnerProposal").objects.filter(event=event).exists()
