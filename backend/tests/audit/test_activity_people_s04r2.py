"""screens-04-r2 F2: the activity feed's "Done by" search finds everybody the reader's own feed shows as an actor."""
import pytest
from django.urls import reverse

from apps.audit import services as audit
from apps.groupings import assign, services
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import grant_staff_role, make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def _found(actor, space, term):
    response = authenticated_client(actor).get(reverse("admin-activity-people", args=[space.pk]), {"q": term})
    assert response.status_code == 200
    assert all(set(row) == {"id", "username", "name"} for row in response.data["results"])
    return [row["id"] for row in response.data["results"]]


def _acted(actor, space):
    audit.record(actor, "makerspace.updated", makerspace=space, target=space, meta={"fields": ["name"]})


def test_staff_who_are_no_members_are_found_once_and_never_across_spaces():
    space, other = live_space("actp-space", MODULE_KEYS), live_space("actp-other", MODULE_KEYS)
    boss = make_staff(space, username="actp-boss")
    ravi, both = make_staff(space, username="actp-ravi"), make_member(space, username="actp-both")
    grant_staff_role(both, space)
    foreign, silent = make_staff(other, username="actp-ravi-away"), make_member(space, username="actp-ravi-quiet")
    for person in (ravi, ravi, both):
        _acted(person, space)
    _acted(foreign, other)
    assert not MakerspaceMembership.objects.filter(makerspace=space, user=ravi).exists()
    assert _found(boss, space, "ACTP-ravi") == [ravi.pk] and silent.pk not in _found(boss, space, "actp")
    assert _found(boss, space, "actp-both") == [both.pk]


def test_the_search_needs_two_letters_and_standing_in_the_space():
    space, other = live_space("actp-gate", MODULE_KEYS), live_space("actp-gate2", MODULE_KEYS)
    client = authenticated_client(make_staff(space, username="actp-gate-boss"))
    assert client.get(reverse("admin-activity-people", args=[space.pk]), {"q": "a"}).status_code == 400
    assert client.get(reverse("admin-activity-people", args=[other.pk]), {"q": "actp"}).status_code == 404


def test_a_limited_reader_finds_only_people_their_own_feed_names():
    space = live_space("actp-scope", MODULE_KEYS)
    boss, lead = make_staff(space, username="actp-sboss"), make_staff(space, username="actp-slead")
    region = services.create_dimension(boss, space, name="Region")
    north = services.create_value(boss, region, name="North")
    assign.set_staff_scope(boss, MakerspaceMembership.staff_tracks.get(makerspace=space, user=lead), [north.pk])
    _acted(boss, space)
    assert boss.pk in _found(boss, space, "actp-s") and boss.pk not in _found(lead, space, "actp-s")
