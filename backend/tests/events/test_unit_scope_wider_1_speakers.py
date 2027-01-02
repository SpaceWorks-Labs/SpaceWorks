"""unit-scope-wider-1 F9: speaker links to accounts stay in a limited organiser's unit; the public credit does not hide."""
import pytest
from django.urls import reverse

from apps.events.models import EventSpeaker
from tests.events.checkin_helpers import client_for
from tests.events.test_unit_scope_1 import World

pytestmark = pytest.mark.django_db


@pytest.fixture
def world():
    return World("wider-1-speakers")


def test_speakers_of_another_unit_keep_their_credit_but_not_their_account(world):
    speakers = {name: EventSpeaker.objects.create(
        makerspace=world.space, event=world.event, user=user, display_name=name.title(), linked_via="staff_assigned",
        assigned_by=world.boss)
        for name, user in (("near", world.near), ("far", world.far))}
    url = reverse("admin-event-speakers", kwargs={"pk": world.event.pk})
    listed = {row["display_name"]: row["user"] for row in client_for(world.lead).get(url).data["results"]}
    assert listed["Far"] is None and listed["Near"]["id"] == world.near.pk
    assert all(row["user"] for row in client_for(world.boss).get(url).data["results"])

    remove = reverse("admin-event-speaker-remove", kwargs={"pk": speakers["far"].pk})
    assert client_for(world.lead).post(remove, {}, format="json").status_code == 404
    speakers["far"].refresh_from_db()
    assert speakers["far"].removed_at is None
    assert client_for(world.boss).post(remove, {}, format="json").status_code == 200


def test_someone_of_another_unit_is_not_made_a_speaker(world):
    url = reverse("admin-event-speakers", kwargs={"pk": world.event.pk})
    assert client_for(world.lead).post(url, {"user_id": world.far.pk}, format="json").status_code == 404
    assert not EventSpeaker.objects.filter(event=world.event).exists()
