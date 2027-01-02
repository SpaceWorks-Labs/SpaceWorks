"""unit-scope-wider-1 F4 (decision 2303): the badge desk stays in a limited role's unit.

Anyone else's badge needs that person's own check-in code, one at a time, and the answer holds only what is printed.
"""
import pytest
from django.urls import reverse

from apps.events import badge_desk
from apps.events.models import EventRegistration
from tests.events.checkin_helpers import client_for
from tests.events.test_unit_scope_1 import World
from tests.parity_0120.e_b2.helpers import FEATURES, publish_badge

ROW = {"registration_id": 7, "card_id": 3, "name": "Priya Raman", "role": "attendee", "role_label": "Attendee",
       "team": "", "crew_kind": "Mentor", "answers": {"field:size": "M"}, "photo_card_id": 3, "provisional": False,
       "status": "attended", "checkin_payload": "code"}


def test_a_scanned_badge_holds_only_what_its_design_prints():
    row = badge_desk.only_printed(ROW, {"name", "field:size"})
    assert row == {"registration_id": 7, "card_id": None, "photo_card_id": None, "name": "Priya Raman",
                   "role": "attendee", "role_label": "", "team": "", "crew_kind": "", "answers": {"field:size": "M"},
                   "provisional": False, "checkin_payload": "code"}
    assert badge_desk.only_printed(ROW, {"role", "crew_kind"})["name"] == ""
    assert badge_desk.only_printed(ROW, {"role", "crew_kind"})["crew_kind"] == "Mentor"


@pytest.fixture
def desk():
    world = World("wider-1-desk")
    world.space.enabled_features = sorted(set(world.space.enabled_features) | set(FEATURES))
    world.space.save(update_fields=["enabled_features"])
    publish_badge(world.space, world.event, world.boss)
    world.url = reverse("admin-event-badge-desk", kwargs={"pk": world.event.pk})
    return world


@pytest.mark.django_db
def test_a_set_of_badges_holds_only_the_unit(desk):
    for actor, expected in ((desk.lead, {"near"}), (desk.boss, {"near", "far"})):
        response = client_for(actor).get(desk.url, {"status_set": "all"})
        assert response.status_code == 200, response.data
        assert {row["name"] for row in response.data["badges"]} == expected
        assert response.data["designs"] and response.data["roles"]


@pytest.mark.django_db
def test_another_units_badge_is_never_given_by_id(desk):
    far, near = desk.rows["far"].pk, desk.rows["near"].pk
    assert client_for(desk.lead).get(desk.url, {"registration_id": far}).status_code == 404
    assert client_for(desk.lead).get(desk.url, {"registration_id": near}).data["badge"]["name"] == "near"
    assert client_for(desk.boss).get(desk.url, {"registration_id": far}).data["badge"]["name"] == "far"


@pytest.mark.django_db
def test_the_persons_own_code_prints_one_badge_with_the_printed_parts_only(desk):
    far = EventRegistration.objects.get(pk=desk.rows["far"].pk)
    response = client_for(desk.lead).post(desk.url, {"checkin_token": str(far.checkin_token)}, format="json")
    assert response.status_code == 200, response.data
    badge = response.data["badge"]
    assert badge["registration_id"] == far.pk and "badges" not in response.data
    assert "status" not in badge and badge["card_id"] is None
    for wrong in ({"checkin_token": "00000000-0000-4000-8000-000000000000"}, {"checkin_token": "x"}):
        assert client_for(desk.lead).post(desk.url, wrong, format="json").status_code == 404
    assert client_for(desk.lead).post(desk.url, {"registration_id": far.pk}, format="json").status_code == 400
    EventRegistration.objects.filter(pk=far.pk).update(status="cancelled")
    assert client_for(desk.lead).post(desk.url, {"checkin_token": str(far.checkin_token)},
                                      format="json").status_code == 404
