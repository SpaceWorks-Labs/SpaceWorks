"""Originally issued bearer URLs hide while off and restore the same event/shift UIDs."""
from urllib.parse import urlsplit

import pytest
from django.core.cache import cache
from django.urls import reverse
from icalendar import Calendar
from rest_framework.test import APIClient

from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import http_cycle
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = pytest.mark.django_db


def calendar_uids(response):
    assert response_pair(response) == (200, None)
    return [str(component["uid"]) for component in Calendar.from_ical(response.content).walk("VEVENT")]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events.calendar_feed", "events.shifts_feed", "events.public_feed"])
def test_calendar_switch_off_preserves_issued_feed_and_restores_seeded_events(key, native):
    space, _, foreign, rows = world(False)
    client = member_client(rows["membership"].user, native)
    foreign = member_client(foreign.handler._force_user, native)
    kwargs = {"makerspace_id": space.pk}
    uid = "event-{}@spaceworks".format(rows["event"].calendar_uid)
    if key == "events.public_feed":
        name, kwargs = "public-listed-events-calendar", {"makerspace_slug": space.slug}
        def public_other(enabled, switched):
            cache.clear()
            with no_domain_writes():
                response = foreign.get(reverse(name, kwargs=kwargs))
            if enabled:
                assert_uids(response, [uid])
            else:
                assert response_pair(response) == (404, "not_found")
        http_cycle(space, client, key, name, kwargs, off=(404, "not_found"), observe=public_other,
            inspect=lambda response: assert_uids(response, [uid]),
            missing_kwargs={"makerspace_slug": "missing-cx11a-space"},
            extra_switches=(("events", (404, "not_found")),))
        return
    name = "member-event-calendar-feed" if key == "events.calendar_feed" else "member-personal-calendar-feed"
    if key == "events.shifts_feed":
        kwargs["kind"] = "shifts"
        signup = rows["signup"]
        signup.state = "approved"
        signup.save(update_fields=["state"])
        uid = "shift-{}@spaceworks".format(signup.pk)
    issued = client.post(reverse(name, kwargs=kwargs), {"confirm_bearer_risk": True}, format="json")
    assert response_pair(issued) == (200, None), issued.data
    hint, original_url = issued.data["token_hint"], issued.data["feed_url"]
    path = urlsplit(original_url).path
    anonymous = APIClient()
    missing_pair = (403, "permission_denied") if key == "events.calendar_feed" else (404, "feature_disabled")

    def observe(enabled, switched):
        cache.clear()
        with no_domain_writes():
            response = anonymous.get(original_url)
        if enabled:
            assert_uids(response, [uid])
        else:
            assert response_pair(response) == (404, "not_found")
        cache.clear()
        with no_domain_writes():
            wrong_space = anonymous.get(path.replace("/" + space.slug + "/", "/missing-cx11a-space/", 1))
        assert response_pair(wrong_space) == (404, "not_found")
        missing_url = reverse("public-event-calendar-feed" if key == "events.calendar_feed" else "public-shift-calendar-feed",
            kwargs={"makerspace_slug": space.slug, "raw_token": "A" * 43})
        assert urlsplit(original_url).path != missing_url
        cache.clear()
        with no_domain_writes():
            missing = anonymous.get(missing_url)
        assert response_pair(missing) == (404, "not_found")
        cache.clear()
        with no_domain_writes():
            other = foreign.get(reverse(name, kwargs=kwargs))
        if key == "events.calendar_feed":
            # Member membership resolution refuses missing/foreign equally (494).
            assert response_pair(other) == (403, "permission_denied")
        else:
            # 9bcdea0fb `_require_personal_surface` (733/1204): a person with no membership, inbox rows or staff
            # actions here gets exactly the missing-space answer, whether the feed is on or off, and never the
            # issued bearer token.
            with no_domain_writes():
                absent = foreign.get(reverse(name, kwargs={**kwargs, "makerspace_id": 2147483647}))
            assert response_pair(other) == (404, "feature_disabled")
            assert other.json() == absent.json()

    module_code = "module_disabled" if key == "events.calendar_feed" else "feature_disabled"
    http_cycle(space, client, key, name, kwargs,
        inspect=lambda response: same_hint(response, hint), observe=observe,
        missing_kwargs={**kwargs, "makerspace_id": 2147483647}, missing_pair=missing_pair,
        extra_switches=(("events", (404, module_code)),))
    cache.clear()
    assert_uids(anonymous.get(original_url), [uid])


def assert_uids(response, expected):
    assert calendar_uids(response) == expected


def same_hint(response, hint):
    assert response.data["token_hint"] == hint
