"""The staff team pickers search the whole event by name and state (screens-03 F4, F25)."""
import pytest

from apps.events.hackathons.team_models import HackathonTeam
from apps.events.hackathons.views_admin_teams import _named


def where(params):
    return str(_named(HackathonTeam.objects.filter(event_id=4), params).query).split("WHERE", 1)[1]


@pytest.mark.parametrize("params", [{}, {"q": "  ", "state": ""}])
def test_an_empty_search_lists_every_team_of_the_event(params):
    sql = where(params)
    assert '"event_id" = 4' in sql and "LIKE" not in sql.upper() and '"state"' not in sql


def test_name_and_state_narrow_the_event_list():
    sql = where({"q": " Robo ", "state": "forming"})
    assert '"event_id" = 4' in sql and "%Robo%" in sql.replace("%%", "%") and '"state" = forming' in sql


def test_a_registration_row_carries_the_member_so_forms_can_pick_a_person():
    from apps.events.serializers_registration_admin import EventRegistrationAdminSerializer
    assert "member_id" in EventRegistrationAdminSerializer().fields
