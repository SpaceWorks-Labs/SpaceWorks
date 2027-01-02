"""B01 r5 F1-F3 against PostgreSQL."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events import attendance_confirmation
from apps.events.hackathons.admission_maintenance import expire_due, renew_missed_offers
from apps.events.hackathons.admission_models import HackathonApplication
from apps.events.models import Event, EventRegistration
from apps.events.models_participation import EventAttendanceReply
from apps.events.services import cancel_registration, register
from tests.events.programme.admission.test_support import submitted, world  # noqa: F401
from tests.events.ticketing_helpers import account, event_space, open_event

pytestmark = pytest.mark.django_db(transaction=True)


def test_registering_again_starts_with_a_clean_answer():
    space = event_space("clean-answer")
    event = open_event(space, capacity=5)
    person = account("again")
    contacts = {"name": person.username, "email": person.email, "phone": person.phone}
    first = register(event, member=person, **contacts)
    EventAttendanceReply.objects.create(makerspace=space, event=event, registration=first, asked_at=timezone.now(),
                                        answer="no", effect="released")
    cancel_registration(first, actor=None)

    again = register(event, member=person, **contacts)

    assert again.pk == first.pk and again.status == EventRegistration.Status.REGISTERED
    assert not EventAttendanceReply.objects.filter(registration=again).exists()
    assert attendance_confirmation.holds_place(again)


def _offer(world, ago):
    offer = submitted(world, state="offered")
    HackathonApplication.objects.filter(pk=offer.pk).update(
        offered_at=timezone.now() - timedelta(days=30), rsvp_due_at=timezone.now() - ago)
    return offer


def test_a_renewed_offer_that_lapses_again_is_not_renewed(world):
    offer = _offer(world, timedelta(days=3))
    assert renew_missed_offers(event_id=world.event.pk) == 1
    HackathonApplication.objects.filter(pk=offer.pk).update(rsvp_due_at=timezone.now() - timedelta(hours=3))

    assert renew_missed_offers(event_id=world.event.pk) == 0
    assert expire_due(event_id=world.event.pk) == 1


def test_a_renewal_never_passes_the_start(world):
    start = timezone.now() + timedelta(hours=2)
    Event.objects.filter(pk=world.event.pk).update(starts_at=start, ends_at=start + timedelta(hours=2))
    offer = _offer(world, timedelta(days=3))

    assert renew_missed_offers(event_id=world.event.pk) == 1

    offer.refresh_from_db()
    assert offer.rsvp_due_at == start


def test_offers_of_a_completed_event_close_without_a_notice(world):
    offer = _offer(world, timedelta(days=3))
    Event.objects.filter(pk=world.event.pk).update(status="completed")

    assert expire_due(event_id=world.event.pk) == 1

    offer.refresh_from_db()
    assert offer.state == "expired" and world.notices == []
