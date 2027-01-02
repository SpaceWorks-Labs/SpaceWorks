"""Round 25 shard 05 (decisions 627, 760): the offline CHECK-IN STATION session on the real station world of ``tests/events/test_event_checkin_station.py`` (rotated station credential, real PIN digest), New York space.

The station window is ``[starts_at - EVENT_CHECKIN_WINDOW_BEFORE_HOURS, ends_at + EVENT_CHECKIN_WINDOW_AFTER_HOURS]`` in ELAPSED hours and is inclusive at both ends; the cookie lives to ``ends_at + after + sync grace``.

* ``services_station.start_session``        a session starts AT the opening and AT the closing instant, refused one tick before / after (always the same ``STATION_REFUSAL``)
* ``views_checkin_station.EventStationSessionView.post`` 204 inside the window with a cookie whose ``max-age`` is the seconds left to the sync deadline; 403 outside it
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from cryptography.fernet import Fernet
from django.conf import settings as django_settings
from django.core.cache import cache
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIRequestFactory

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
_E = "events."
ORIGIN = "http://localhost:5000"


def _world(case, patch):
    from django.urls import reverse
    from apps.makerspaces.models import Makerspace
    from tests.events.checkin_helpers import client_for, make_event, make_space, make_staff
    patch.setattr(django_settings, "API_CLIENT_ENC_KEY", Fernet.generate_key().decode("ascii"), raising=False)
    patch.setattr(django_settings, "EVENT_STATION_PIN_PEPPER", "census-r25-station-pin-pepper-0123456789abcdef", raising=False)
    patch.setattr(django_settings, "CORS_ALLOWED_ORIGINS", [ORIGIN], raising=False)
    cache.clear()
    end = case.bounds[1]
    space = make_space("station-" + uuid4().hex[:8])
    space.enabled_features = [*space.enabled_features, "events.offline_checkin"]
    space.save(update_fields=["enabled_features"])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    event = make_event(space, starts_at=end + 3 * DAY, ends_at=end + 3 * DAY + timedelta(hours=2))
    staff = make_staff(space)
    freeze(patch, end - DAY)
    response = client_for(staff).post(reverse("admin-event-check-in-station-rotate", kwargs={"pk": event.pk}), {}, format="json")
    assert response.status_code == 200, response.data
    opens = event.starts_at - timedelta(hours=django_settings.EVENT_CHECKIN_WINDOW_BEFORE_HOURS)
    closes = event.ends_at + timedelta(hours=django_settings.EVENT_CHECKIN_WINDOW_AFTER_HOURS)
    return event, response.data, opens, closes, closes + timedelta(hours=django_settings.EVENT_CHECKIN_SYNC_GRACE_HOURS)


def _probes(opens, closes):
    return ((opens - EDGE, False), (opens, True), (closes, True), (closes + EDGE, False))


def start(scenario, patch):
    from apps.events.services_station import STATION_REFUSAL, start_session
    event, payload, opens, closes, _ = _world(scenario, patch)
    for at, open_ in _probes(opens, closes):
        freeze(patch, at)
        try:
            got_event, _credential, _session, cookie, deadline = start_session(payload["public_token"], pin=payload["pin"])
            refused = None
        except PermissionDenied as error:
            refused = error
        if open_:
            assert refused is None and got_event.pk == event.pk and cookie, (scenario.name, at, refused)
            assert deadline == closes + timedelta(hours=django_settings.EVENT_CHECKIN_SYNC_GRACE_HOURS), (scenario.name, at)
        else:
            assert refused is not None and str(refused.detail) == str(STATION_REFUSAL), (scenario.name, at, refused)


def view(scenario, patch):
    from django.urls import reverse
    from apps.events.views_checkin_station import EventStationSessionView
    event, payload, opens, closes, deadline = _world(scenario, patch)
    url = reverse("event-check-in-station-session", kwargs={"public_token": payload["public_token"]})
    for at, open_ in _probes(opens, closes):
        freeze(patch, at)
        cache.clear()
        request = APIRequestFactory().post(url, {"pin": payload["pin"]}, format="json", HTTP_ORIGIN=ORIGIN, HTTP_X_STATION_CSRF="present")
        response = EventStationSessionView.as_view()(request, public_token=payload["public_token"])  # the census HTTP client refuses a second dispatch after the rotate's gate locks
        if open_:
            assert response.status_code == 204, (scenario.name, at, response.status_code)
            cookie = response.cookies["sw_event_station"]
            assert int(cookie["max-age"]) == int((deadline - at).total_seconds()), (scenario.name, at, cookie["max-age"])
        else:
            assert response.status_code == 403, (scenario.name, at, response.status_code)


def admit_pin(scenario, patch):
    from apps.audit.models import AuditLog
    from apps.tenant_migration.http_tenant_protocols import admits_station_pin

    event, payload, opens, closes, _ = _world(scenario, patch)
    request = NS(data={"pin": payload["pin"]}, headers={"Origin": ORIGIN, "X-Station-CSRF": "present"},
                 resolver_match=NS(url_name="event-check-in-station-session"))
    view = NS(request=request, kwargs={"public_token": payload["public_token"]})
    before = AuditLog.objects.filter(makerspace_id=event.makerspace_id).count()
    for at, open_ in _probes(opens, closes):
        freeze(patch, at)
        assert admits_station_pin(view, {event.makerspace_id}) is open_
        assert admits_station_pin(view, {event.makerspace_id + 1}) is False
    assert AuditLog.objects.filter(makerspace_id=event.makerspace_id).count() == before


def end_session(scenario, patch):
    from apps.events.services_station import end_session, start_session
    from apps.makerspaces.models_station_leases import StationSessionRevocation

    event, payload, opens, _, deadline = _world(scenario, patch)
    for at, revoked in ((deadline - EDGE, True), (deadline, True), (deadline + EDGE, False)):
        freeze(patch, opens)
        _, credential, session_id, cookie, expiry = start_session(payload["public_token"], pin=payload["pin"])
        assert expiry == deadline
        freeze(patch, at)
        assert end_session(event, public_token=payload["public_token"], cookie_value=cookie) is None
        assert end_session(event, public_token=payload["public_token"], cookie_value=cookie) is None
        rows = StationSessionRevocation.objects.filter(session_id=session_id, station_id=credential.station_id)
        assert list(rows.values_list("expires_at", flat=True)) == ([deadline] if revoked else [])


CASES = {
    key(_E + "services_station", "start_session"): start,
    key(_E + "views_checkin_station", "EventStationSessionView.post"): view,
    key(_E + "services_station", "end_session"): end_session,
    key("tenant_migration.http_tenant_protocols", "admits_station_pin"): admit_pin,
}
DATABASE_CASES = set(CASES)
