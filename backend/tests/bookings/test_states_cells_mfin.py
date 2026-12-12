"""MACH-FINISH: the closed state of the booking website release route, with the exact typed refusal."""
import pytest
from django.urls import reverse

from apps.bookings.models import BookableSpace
from apps.bookings.models_website import BookingResourcePage
from tests.bookings import website_routes_cx11b_g1 as website
from tests.bookings.route_support_cx11b_g1 import send, world

pytestmark = pytest.mark.django_db


def test_website_release_on_a_deactivated_space_is_refused_and_the_page_stays_as_it_was(monkeypatch):
    route = next(r for r in website.ROUTES if r.name == "admin-booking-website-release")
    w = world(route, False)
    website.setup(w, monkeypatch)
    w.url = reverse(route.name, kwargs=w.kwargs)
    page = BookingResourcePage.objects.get(space=w.room)
    before = (page.released, page.revision)
    BookableSpace.objects.filter(pk=w.room.pk).update(is_active=False)
    response = send(w, w.client)
    assert response.status_code == 400
    assert [str(item) for item in response.data] == ["Only an active public resource can release its website."]
    page.refresh_from_db()
    assert (page.released, page.revision) == before
    BookableSpace.objects.filter(pk=w.room.pk).update(is_active=True)
    assert send(w, w.client).status_code == 200

