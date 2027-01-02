from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events.services_station import STATION_COOKIE_NAME
from tests.events.checkin_helpers import make_event, make_space, make_staff
from tests.events.test_event_checkin_station import (
    STATION_HEADERS, enable_offline, rotate_station, start_station, station_settings, station_url,  # noqa: F401
)


pytestmark = pytest.mark.django_db


def test_station_reload_reuses_httponly_cookie_without_renewing_it_and_respects_revocation():
    space = make_space("lim-h2-reload")
    enable_offline(space)
    event = make_event(space, starts_at=timezone.now() - timedelta(minutes=5))
    payload = rotate_station(event, make_staff(space))
    station, minted = start_station(payload)
    assert minted.status_code == 204
    assert minted.cookies[STATION_COOKIE_NAME]["httponly"]
    url = station_url("event-check-in-station-session", payload["public_token"])
    resumed = station.get(url, **STATION_HEADERS)
    assert resumed.status_code == 204 and resumed["Cache-Control"] == "private, no-store"
    assert not resumed.cookies and not resumed.content
    assert AuditLog.objects.filter(makerspace=space, action="event.station_session_started").count() == 1
    for refused in (APIClient().get(url, **STATION_HEADERS), station.get(url)):
        assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")

    copy = APIClient()
    copy.cookies[STATION_COOKIE_NAME] = minted.cookies[STATION_COOKIE_NAME].value
    assert station.delete(url, **STATION_HEADERS).status_code == 204
    revoked = copy.get(url, **STATION_HEADERS)
    assert (revoked.status_code, revoked.data["code"]) == (403, "permission_denied")
    assert AuditLog.objects.filter(makerspace=space, action="event.station_session_ended").count() == 1
