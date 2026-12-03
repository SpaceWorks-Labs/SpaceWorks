"""Fresh event check-in links presence only in spaces with both modules on."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.audit.models import AuditLog
from apps.events.models import EventCheckInEvent, EventRegistration
from apps.presence.models import PresenceSession
from tests.events.checkin_helpers import client_for, make_event, make_member, make_staff, register
from tests.modules.family_helpers import family_space

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("events_on", [False, True])
@pytest.mark.parametrize("presence_on", [False, True])
def test_event_and_staff_presence_check_in_follow_their_independent_switches(
    events_on, presence_on, django_capture_on_commit_callbacks,
):
    modules = [key for key, on in (("events", events_on), ("presence", presence_on)) if on]
    space = family_space("mm2-event-presence", "member_accounts", *modules)
    api = client_for(make_staff(space))
    attendee = make_member(space, "attendee")
    visitor = make_member(space, "visitor")
    now = timezone.now()
    event = make_event(space, starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1))
    registration = register(event, attendee)
    url = reverse("admin-event-registration-mark-attended", args=[registration.pk])
    with django_capture_on_commit_callbacks(execute=True):
        result = api.post(url, {"source": "qr"}, format="json")
    registration.refresh_from_db()
    evidence = EventCheckInEvent.objects.filter(registration=registration)
    audit = AuditLog.objects.filter(makerspace=space, action="event.registration_attended")
    linked = PresenceSession.objects.filter(event_registration=registration)
    if events_on:
        assert (result.status_code, registration.status) == (200, EventRegistration.Status.ATTENDED)
        assert evidence.get().source == EventCheckInEvent.Source.QR
        assert audit.count() == 1
    else:
        assert (result.status_code, result.data["code"]) == (404, "module_disabled")
        assert registration.status == EventRegistration.Status.REGISTERED
        assert not evidence.exists() and not audit.exists()
    if events_on and presence_on:
        assert (linked.get().account_id, linked.get().status) == (attendee.pk, "attending_event")
    else:
        assert not linked.exists()

    result = api.post(
        reverse("admin-presence-start", args=[space.pk]),
        {"account_id": visitor.pk, "duration_minutes": 60}, format="json",
    )
    visits = PresenceSession.objects.filter(makerspace=space, account=visitor)
    if presence_on:
        assert result.status_code == 201
        visit = visits.get()
        assert parse_datetime(result.data["started_at"]) == visit.started_at
        assert visit.event_registration_id is None
    else:
        assert (result.status_code, result.data["code"]) == (404, "not_found")
        assert not visits.exists()
