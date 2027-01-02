"""Public TV and combined-feed consumers preserve content across independent switches."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from icalendar import Calendar

from apps.bookings.models import BookableSpace, Booking
from apps.events.calendar_feed_tokens import issue_or_rotate
from apps.events.models import PersonalCalendarFeed
from apps.makerspaces.platform import bootstrap_payload
from apps.presence.models import PresenceSession
from apps.presence.models_anthias import SpaceNowConfig
from tests.accounts.account_factories import make_membership
from tests.return_helpers import make_user
from tests.presence.routes_support_cx11b_g6 import seed
from tests.census.creator_observations_census_D01 import snapshot
from tests.census.switches_census_D13 import flip_module, set_feature, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_presence, pytest.mark.area_bookings,
              pytest.mark.area_events, pytest.mark.area_email]


def test_public_tv_reads_remain_exact_with_devices_off(settings):
    settings.PUBLIC_APP_BASE_URL = "https://testserver"
    space = world("d13-tv", {"presence", "devices"})
    person = make_user("d13-tv-visitor")
    session, _, _ = seed(space, person)
    config = SpaceNowConfig.objects.create(makerspace=space, sections=["opening_hours"], privacy="counts", refresh_seconds=60)
    client = APIClient()
    kept = snapshot((PresenceSession.objects.filter(pk=session.pk), SpaceNowConfig.objects.filter(pk=config.pk)))
    for phase in ("on", "off", "restored"):
        if phase != "on":
            flip_module(space, "devices", on=phase == "restored")
        response = client.get(reverse("public-presence-now-config", kwargs={"makerspace_slug": space.slug}))
        assert (response.status_code, response.data) == (200, {
            "sections": ["opening_hours"], "privacy": "counts", "refresh_seconds": 60})
        people = client.get(reverse("public-presence-here-now", kwargs={"makerspace_slug": space.slug}))
        assert people.status_code == 200
        assert (people.data["total"], people.data["others_count"], people.data["people"]) == (1, 1, [])
        assert snapshot((PresenceSession.objects.filter(pk=session.pk), SpaceNowConfig.objects.filter(pk=config.pk))) == kept


def test_public_combined_feed_uses_the_same_token_while_bookings_is_off():
    space = world("d13-combined", {"bookings", "events", "membership"}, features={"calendar.combined_feed"})
    user = make_user("d13-combined-owner")
    make_membership(user, space)
    room = BookableSpace.objects.create(makerspace=space, name="D13 feed room", is_public=True)
    start = timezone.now() + timedelta(days=2)
    booking = Booking.objects.create(space=room, member=user, name="Retained booker", email=user.email,
        starts_at=start, ends_at=start + timedelta(hours=1), status="confirmed")
    feed, token = issue_or_rotate(space, user, "combined")
    kept = snapshot((Booking.objects.filter(pk=booking.pk), PersonalCalendarFeed.objects.filter(pk=feed.pk)))
    url = reverse("public-combined-calendar-feed", kwargs={"makerspace_slug": space.slug, "raw_token": token})
    client = APIClient()
    expected_uid = str(booking.public_token)
    for phase in ("on", "off", "restored"):
        if phase != "on":
            flip_module(space, "bookings", on=phase == "restored")
        response = client.get(url)
        assert response.status_code == 200, response.content
        uids = [str(component["uid"]) for component in Calendar.from_ical(response.content).walk("VEVENT")]
        assert uids == ([] if phase == "off" else [f"booking-{expected_uid}@spaceworks"])
        assert snapshot((Booking.objects.filter(pk=booking.pk), PersonalCalendarFeed.objects.filter(pk=feed.pk))) == kept


def test_email_bootstrap_flag_changes_without_rewriting_settings():
    space = world("d13-email-bootstrap", {"email"})
    settings_fields = {"smtp_host": space.smtp_host, "smtp_username": space.smtp_username}
    for phase in ("on", "off", "restored"):
        if phase != "on":
            flip_module(space, "email", on=phase == "restored")
        space.refresh_from_db()
        assert ("email" in bootstrap_payload(space)["modules"]) is (phase != "off")
        assert {key: getattr(space, key) for key in settings_fields} == settings_fields
