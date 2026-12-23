"""Line-web-02-r4 F2: the website programme and the volunteering payloads carry the event's zone."""
from types import SimpleNamespace

import pytest

from apps.events.contributions import serializers as contribution_serializers
from apps.events.mentoring import projections as mentoring_projections, serializers as mentoring_serializers
from apps.events.models import Event, EventSeries
from apps.events.serializers_website import PublicWebsiteSerializer, WebsiteSerializer
from apps.events.website_projection import project_page, zone_of


@pytest.mark.parametrize("serializer", [
    WebsiteSerializer, PublicWebsiteSerializer, contribution_serializers.ShiftSerializer,
    contribution_serializers.AdminShiftSerializer, contribution_serializers.SignupSerializer,
    mentoring_serializers.BookingSerializer, mentoring_serializers.HelpSerializer,
])
def test_each_serializer_lists_the_zone(serializer):
    assert "timezone_name" in serializer().fields


def test_zone_of_an_event_and_a_series():
    assert zone_of(Event(timezone_name="Asia/Kolkata")) == "Asia/Kolkata"
    assert zone_of(EventSeries(recurrence_timezone="Europe/Berlin")) == "Europe/Berlin"


def test_an_event_without_a_page_still_names_its_zone():
    assert project_page(Event(timezone_name="Asia/Kolkata"), None)["timezone_name"] == "Asia/Kolkata"


def test_a_booking_names_its_events_zone():
    row = SimpleNamespace(pk=1, event_id=2, version=1, state="booked", slot_id=3, team_id=None,
                          slot=SimpleNamespace(task="Mentoring", starts_at=None, ends_at=None),
                          event=SimpleNamespace(timezone_name="Asia/Kolkata"))
    assert mentoring_projections.booking(row)["timezone_name"] == "Asia/Kolkata"


@pytest.mark.django_db
def test_a_shift_of_an_asia_kolkata_event_names_that_zone(settings):
    from apps.events.contributions import projections
    from apps.events.contributions.models import EventShiftSignup
    from tests.events.programme.contributions.helpers import setup_shift
    space, event, _, shift, users, roles, _adapter = setup_shift(settings)
    Event.objects.filter(pk=event.pk).update(timezone_name="Asia/Kolkata")
    shift.event.refresh_from_db()
    assert projections.shift(shift)["timezone_name"] == "Asia/Kolkata"
    signup = EventShiftSignup.objects.create(event=event, makerspace=space, shift=shift,
                                             assignment=roles[0], member=users[0], state="approved")
    signup.event.refresh_from_db()
    assert projections.signup(signup)["timezone_name"] == "Asia/Kolkata"
