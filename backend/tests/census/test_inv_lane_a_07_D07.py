"""D07 inventory lane A: the private booking calendar feed link (`public-booking-feed`), decision 1081 items 1 and 3.

The link is the credential: the production minting route (`member-booking-feed-settings` POST) issues it to the home member, and the
anonymous feed route answers it (200). Then ONE value is replaced: an UNKNOWN token (well-formed, names nothing) and a FOREIGN public
slug carrying the home token must both be refused 404 with the SAME body, a MISSING slug answers the same 404, and nothing is written
(no feed row changes). Pins: kind `lane_signed` (one case per slot, no transport axis)."""
import pytest

from tests.census.inv_lane_a_03_D07 import SIGNED, pinned
from tests.census.inv_pins_D07 import case_id, qualifying
from tests.census.inventory_census_D07 import operations
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_a_signed, pytest.mark.inv_bookings]
NAME = "public-booking-feed"
UNKNOWN_TOKEN = "A" * 43  # matches the route's `[A-Za-z0-9_-]{43}` shape, digest names no feed


def params():
    op = next(op for op in operations() if op.bare_name == NAME and op.method == "GET")
    found = [(case_id(op, selector), selector) for selector in ("raw_token", "makerspace_slug")]
    return [pytest.param(selector, id=ident) for ident, selector in found if qualifying(lane="a") or ident in pinned(SIGNED)]


@pytest.mark.parametrize("selector", params())
def test_feed_link_refuses_an_unknown_token_or_a_foreign_or_missing_slug(selector, object_world):
    from django.urls import reverse
    from rest_framework.test import APIClient
    from apps.bookings.models import BookingCalendarFeed
    from tests.census.inv_lane_a_01_D07 import _ensure_member
    from tests.census.inv_probe_D07 import worlds
    home, away = worlds(object_world)
    _ensure_member(home)
    issued = object_world.clients["browser"].post(reverse("member-booking-feed-settings", kwargs={"makerspace_slug": home.space.slug}))
    assert issued.status_code == 200, (issued.status_code, getattr(issued, "data", None))
    token = issued.data["feed_url"].rsplit("/", 1)[1].removesuffix(".ics")

    def get(slug, raw):
        return APIClient().get(reverse(NAME, kwargs={"makerspace_slug": slug, "raw_token": raw}))

    assert get(home.space.slug, token).status_code == 200  # the unmodified home link
    before = list(BookingCalendarFeed.objects.order_by("pk").values())
    if selector == "raw_token":
        responses = [get(home.space.slug, UNKNOWN_TOKEN), get(home.space.slug, "B" * 43)]
    else:
        responses = [get(away.space.slug, token), get("d07-missing", token)]
    assert [r.status_code for r in responses] == [404, 404], [(r.status_code, getattr(r, "data", None)) for r in responses]
    assert responses[0].content == responses[1].content, [r.content for r in responses]
    assert list(BookingCalendarFeed.objects.order_by("pk").values()) == before
