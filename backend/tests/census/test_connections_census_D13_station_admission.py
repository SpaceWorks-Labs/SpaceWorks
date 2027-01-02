"""A valid station PIN discloses a write fence only while its capability is live."""
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import pii_access
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.events.services_station import STATION_COOKIE_NAME
from apps.makerspaces.kiosk_station_services import COOKIE_NAME
from apps.makerspaces.models import StationCredential
from apps.space_controls.services_access import lift_read_only, set_read_only
from tests.census.inventory_census_D07 import answer
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world
from tests.events.checkin_helpers import make_event
from tests.events.test_event_checkin_station import STATION_HEADERS, station_settings  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_platform]


@pytest.mark.parametrize("kind", ["event", "kiosk"])
def test_station_pin_fence_admission_conceals_the_lock_when_the_capability_is_off(kind):
    feature = "events.offline_checkin" if kind == "event" else "inventory.kiosk"
    space = world("d13-locked-station", set(), features={feature})
    root = User.objects.get(username="d13-settings-root")
    staff = space._d13_settings_client
    body = {}
    if kind == "event":
        event = make_event(space)
        pii_access.open_grant(root, space, "D13 station admission proof")  # the new PIN opens every name
        created = staff.post(reverse("admin-event-check-in-station-rotate", args=[event.pk]), {}, format="json")
        assert answer(created) == (200, None), created.data
        route = "event-check-in-station-session"
    else:
        created = staff.post(reverse("admin-kiosk-station-list-create", args=[space.pk]),
                             {"name": "Retained kiosk", "kind": "handover"}, format="json")
        assert answer(created) == (201, None), created.data
        route = "kiosk-station-session"
        body["makerspace_slug"] = space.slug
    token = created.data["public_token"]
    body["pin"] = created.data["pin"]
    credentials = StationCredential.objects.filter(public_token=token)
    station_audits = AuditLog.objects.filter(makerspace=space, action__contains="station")
    assert credentials.get().is_enabled
    url, missing = (reverse(route, args=[candidate]) for candidate in (token, uuid4()))
    concealed = (403, "permission_denied")

    def call():
        set_read_only(root, space.pk, "D13 station admission proof")
        try:
            cache.clear()
            client = APIClient()
            response = client.post(url, body, format="json", **STATION_HEADERS)
            absent = client.post(missing, body, format="json", **STATION_HEADERS)
            assert answer(absent) == concealed, absent.data
            if answer(response) == concealed:
                assert response.data == absent.data
            assert STATION_COOKIE_NAME not in client.cookies and COOKIE_NAME not in client.cookies
            return answer(response)
        finally:
            lift_read_only(root, space.pk)

    reader_cycle(
        space, "feature:" + feature, call, expected_on=(423, "space_read_only"), expected_off=concealed,
        readers={("apps/tenant_migration/http_tenant_protocols.py", "admits_station_pin")},
        retained=(credentials, station_audits),
    )
