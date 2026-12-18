"""Issuing a feed in a public space the caller has no tie to answers the unknown-slug 404, never a 500 (decision 1088)."""
import pytest
from django.urls import reverse

from apps.bookings.models_feed import BookingCalendarFeed
from tests.bookings.test_member_booking_api import setup

pytestmark = pytest.mark.django_db


def url(slug):
    return reverse('member-booking-feed-settings', kwargs={'makerspace_slug': slug})


def test_feed_post_in_foreign_public_space_matches_unknown_slug():
    _home, _room, _user, client = setup('feed-dinvd-home')
    foreign, _r, _u, _c = setup('feed-dinvd-foreign')
    foreign_answer = client.post(url(foreign.slug), {}, format='json')
    unknown_answer = client.post(url('feed-dinvd-no-such-space'), {}, format='json')
    assert foreign_answer.status_code == unknown_answer.status_code == 404
    assert foreign_answer.data == unknown_answer.data
    assert not BookingCalendarFeed.objects.exists()


def test_feed_post_in_own_space_still_issues():
    home, _room, _user, client = setup('feed-dinvd-own')
    assert client.post(url(home.slug), {}, format='json').status_code == 200
