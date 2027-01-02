"""Round 33 lane C, shard 01 (decisions 627, 760, 1016): bookings reads and the buffer-change guard on the arrival world.

Every proof builds ``round11_r32c_01_census_D04.arrival_world`` (New York tenant, manager, owner member, instant room and a confirmed booking
stamped to ``[end - 1 h, end]``) and runs the REAL view / service at ``end - 1us``, ``end`` and ``end + 1us``. The views are called routed
(``as_view``) with the same actor their own tests use; nothing is built inside ``cx_world`` (the HTTP guard refuses a held source-gate lock).

* ``views_member.MemberBookingListView.get``     ``upcoming`` lists ``ends_at > now`` (strict), ``past`` lists ``ends_at <= now`` (inclusive)
* ``views_admin_booking_list.SpaceBookingListView.get``  the ``starts_at`` / ``ends_at`` filters are INCLUSIVE instants (``>=`` / ``<=``)
* ``views_feed.PublicBookingFeedView.get``       a booking still counts as upcoming while ``ends_at >= now`` (inclusive): it sorts first, then drops behind the not-yet-started one
* ``services_rules.update_booking_rules``        a longer ``buffer_after`` is checked against confirmed bookings with ``ends_at > now - buffer_after`` (strict): the elapsed edge refuses at ``end + buffer - 1us``
"""
from datetime import timedelta

from icalendar import Calendar
from rest_framework.test import APIClient, APIRequestFactory, force_authenticate

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r32c_01_census_D04 import arrival_world, HOUR
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def _probes(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def _second_booking(w, starts, ends):
    from apps.bookings.models import Booking
    return Booking.objects.create(space=w.resource, member=w.owner, name=w.booking.name, email=w.booking.email,
                                  phone=w.booking.phone, starts_at=starts, ends_at=ends, status="confirmed")


def member_list(invoke, case, patch):
    from apps.bookings.views_member import MemberBookingListView
    w = arrival_world(patch, case.bounds[1])
    for at, upcoming, past in zip(_probes(case), (True, False, False), (False, True, True), strict=True):
        freeze(patch, at)
        for period, listed in (("upcoming", upcoming), ("past", past)):
            request = APIRequestFactory().get("/", {"period": period})
            force_authenticate(request, user=w.owner)
            response = MemberBookingListView.as_view()(request, makerspace_slug=w.tenant.slug)
            assert response.status_code == 200, (case.name, at, period, response.status_code)
            assert (str(w.booking.public_token) in {str(row["public_token"]) for row in response.data["results"]}) is listed, (case.name, at, period)


def admin_list(invoke, case, patch):
    from django.urls import reverse
    from tests.bookings.staff_grant_helpers import client_for
    w = arrival_world(patch, case.bounds[1])
    start, end = w.booking.starts_at, w.booking.ends_at
    client = client_for(w.manager)
    url = reverse("admin-space-booking-list", kwargs={"pk": w.resource.pk})
    for param, value, listed in (("starts_at", start, True), ("starts_at", start + EDGE, False),
                                 ("ends_at", end, True), ("ends_at", end - EDGE, False)):
        response = client.get(url, {param: value.isoformat()})
        assert response.status_code == 200, (case.name, param, response.status_code, getattr(response, "data", None))
        assert (w.booking.pk in {row["id"] for row in response.data["results"]}) is listed, (case.name, param, value)


def feed(invoke, case, patch):
    from django.urls import reverse
    from tests.bookings.staff_grant_helpers import client_for
    end = case.bounds[1]
    w = arrival_world(patch, end)
    later = _second_booking(w, end + HOUR, end + 2 * HOUR)
    issued = client_for(w.owner).post(reverse("member-booking-feed-settings", kwargs={"makerspace_slug": w.tenant.slug}), {}, format="json")
    assert issued.status_code == 200, (case.name, issued.status_code, getattr(issued, "data", None))
    url = issued.data["feed_url"]
    for at, first in zip(_probes(case), (w.booking, w.booking, later), strict=True):
        freeze(patch, at)
        response = APIClient().get(url)
        assert response.status_code == 200, (case.name, at, response.status_code)
        starts = [event["DTSTART"].dt for event in Calendar.from_ical(response.content).walk("VEVENT")]
        assert starts == [first.starts_at, (later if first is w.booking else w.booking).starts_at], (case.name, at, starts)


def buffer_rules(invoke, case, patch):
    from apps.bookings.models import BookableSpace
    from rest_framework import serializers
    w = arrival_world(patch, case.bounds[1])
    end, buffer = case.bounds[1], 10
    _second_booking(w, end, end + HOUR)  # back to back: a longer buffer after the first one overlaps the second
    edge = end + timedelta(minutes=buffer)
    for at, refused in ((edge - EDGE, True), (edge, False), (edge + EDGE, False)):
        BookableSpace.objects.filter(pk=w.resource.pk).update(buffer_after_minutes=0)
        w.resource.refresh_from_db()
        freeze(patch, at)
        try:
            invoke(w.resource, actor=w.manager, buffer_after_minutes=buffer)
            got = False
        except serializers.ValidationError:
            got = True
        assert got is refused, (case.name, at)
        w.resource.refresh_from_db()
        assert w.resource.buffer_after_minutes == (0 if refused else buffer), (case.name, at)


def _k(module, name):
    return key("bookings." + module, name)


CASES = {_k(module, name): callable_case(_k(module, name), fn) for module, name, fn in (
    ("views_member", "MemberBookingListView.get", member_list),
    ("views_admin_booking_list", "SpaceBookingListView.get", admin_list),
    ("views_feed", "PublicBookingFeedView.get", feed),
    ("services_rules", "update_booking_rules", buffer_rules),
)}
# The HTTP reads run in autocommit: a world built in one transaction holds source-gate advisory locks, which the census HTTP guard refuses at dispatch.
TRANSACTIONAL_CASES = frozenset(_k(m, n) for m, n in (("views_member", "MemberBookingListView.get"), ("views_admin_booking_list", "SpaceBookingListView.get"), ("views_feed", "PublicBookingFeedView.get")))
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
