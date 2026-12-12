"""EVT-GAP-D: the member event-calendar feed after revocation (the closed state of `member-event-calendar-feed`).

Live proof: `test_event_calendar_feeds.py::test_feed_is_one_time_bearer_and_rotation_and_revocation_are_immediate`.
A revoked feed token is dead for good (404) and the member can mint a fresh one: the reissue answers 200 with a NEW
path, the new path serves the member's events, the old path stays 404, and the audit trail holds one `created`, one `revoked`
and one `rotated` row (a reissue after revocation is a rotation of the same feed row).
"""
from urllib.parse import urlsplit

import pytest
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from tests.events.checkin_helpers import client_for, make_event, make_member, make_space, register

pytestmark = pytest.mark.django_db


@override_settings(API_CLIENT_AUTH_REQUIRED=True)
def test_a_revoked_event_feed_stays_dead_and_a_fresh_one_can_be_issued():
    space = make_space("evtgd-feed-states")
    member = make_member(space, "evtgd-feed-member")
    register(make_event(space, "EVTGD feed event", is_public=False), member)
    client = client_for(member)
    url = reverse("member-event-calendar-feed", kwargs={"makerspace_id": space.pk})
    issued = client.post(url, {"confirm_bearer_risk": True}, format="json")
    assert issued.status_code == 200, issued.data
    old = urlsplit(issued.data["feed_url"]).path
    assert APIClient().get(old).status_code == 200
    assert client.delete(url).status_code == 204
    assert APIClient().get(old).status_code == 404
    reissued = client.post(url, {"confirm_bearer_risk": True}, format="json")
    assert reissued.status_code == 200, reissued.data
    new = urlsplit(reissued.data["feed_url"]).path
    assert new != old
    assert APIClient().get(old).status_code == 404
    served = APIClient().get(new)
    assert served.status_code == 200 and b"EVTGD feed event" in served.content
    rows = AuditLog.objects.filter(makerspace=space, action__startswith="event.calendar_feed_")
    assert sorted(rows.values_list("action", flat=True)) == [
        "event.calendar_feed_created", "event.calendar_feed_revoked", "event.calendar_feed_rotated"]
    assert client.delete(url).status_code == 204  # revoking the live reissue works the same way
    assert APIClient().get(new).status_code == 404
