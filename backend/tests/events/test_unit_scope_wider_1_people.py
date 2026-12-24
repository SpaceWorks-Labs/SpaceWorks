"""unit-scope-wider-1 F6 F7 (decision 2303): re-accepting and "are you still coming?" stay in the unit."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.events import attendance_confirmation as attendance
from apps.events.hackathons.admission_errors import ProgrammeError
from apps.events.models import EventAttendanceReply, EventAttendanceRound, EventRegistration
from tests.events.checkin_helpers import client_for
from tests.events.test_unit_scope_1 import World

pytestmark = pytest.mark.django_db


@pytest.fixture
def world():
    world = World("wider-1-people")
    world.space.enabled_features = sorted({*world.space.enabled_features, attendance.FEATURE})
    world.space.save(update_fields=["enabled_features"])
    world.event.refresh_from_db()
    return world


def asked(world):
    return set(EventAttendanceReply.objects.filter(event=world.event, reminded_at__isnull=False).values_list(
        "registration__name", flat=True))


def test_a_declined_person_of_another_unit_is_not_re_accepted(world):
    EventRegistration.objects.filter(event=world.event).update(status="rejected")

    def post(actor):
        url = reverse("events-programme-admin-registration-reaccept", kwargs={
            "pk": world.event.pk, "registration_id": world.rows["far"].pk})
        return client_for(actor).post(url, {}, format="json").status_code
    assert post(world.lead) == 404
    world.rows["far"].refresh_from_db()
    assert world.rows["far"].status == "rejected"
    assert post(world.boss) == 200


def test_a_limited_sender_asks_their_unit_and_does_not_block_the_others(world):
    first = attendance.send(world.event, actor=world.lead, kind="confirmation")
    assert first.recipients == 1 and asked(world) == {"near"}
    with pytest.raises(ProgrammeError) as wait:
        attendance.send(world.event, actor=world.lead, kind="reminder")
    assert wait.value.status_code == 429
    assert attendance.next_send_at(world.event, world.lead) == first.created_at + attendance.INTERVAL
    assert attendance.next_send_at(world.event, world.boss) is None

    second = attendance.send(world.event, actor=world.boss, kind="confirmation")
    assert second.recipients == 1 and asked(world) == {"near", "far"}
    near = EventAttendanceReply.objects.get(registration=world.rows["near"])
    assert near.reminded_at == first.created_at, "nobody is asked twice within 12 hours"
    with pytest.raises(ProgrammeError):
        attendance.send(world.event, actor=world.boss, kind="reminder")


def test_each_person_waits_from_their_own_last_email(world):
    attendance.send(world.event, actor=world.lead, kind="confirmation")
    attendance.send(world.event, actor=world.boss, kind="confirmation")
    long_ago = timezone.now() - timedelta(hours=13)
    EventAttendanceReply.objects.filter(registration=world.rows["near"]).update(reminded_at=long_ago)
    assert attendance.send(world.event, actor=world.boss, kind="reminder").recipients == 1


def test_a_round_is_delivered_to_the_people_it_asked_only(world):
    first = attendance.send(world.event, actor=world.lead, kind="confirmation")
    attendance.send(world.event, actor=world.boss, kind="confirmation")
    assert attendance.deliver_round(first.pk) == 1
    assert EventAttendanceRound.objects.get(pk=first.pk).sent == 1
