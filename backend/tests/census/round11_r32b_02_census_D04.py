"""Round 32 lane B shard 02 (decisions 627, 760, 1016): kiosk Station session and operator-lease lifetimes (ELAPSED seconds, not tenant days).

World: a kiosk-enabled space, a space-manager actor and a real Station (``tests.hardware_requests.test_kiosk_online.kiosk_space`` + ``create_station``).

* ``kiosk_station_services.start_session``  the session (and cookie) expires exactly ``KIOSK_STATION_SESSION_TTL_SECONDS`` after the call.
* ``station_views_public.KioskStationSessionView.post``  201 with ``session_expires_at`` = now + TTL and the cookie ``max-age`` = that TTL (routed client).
* ``station_operator_leases.issue_lease``  ``expires_at = min(now + lease TTL, session_expires_at)``: both clamps.
* ``station_operator_leases.resolve_lease``  live while ``expires_at > now`` (one microsecond before expiry resolves, at expiry it is refused).
* ``station_sessions.resolve_session``  the signed expiry is inclusive (``now > expires_at`` refuses): valid at ``expires_at``, refused one microsecond later.
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.conf import settings as dj
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import PermissionDenied

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

ORIGIN = "http://localhost:5000"


def kiosk(patch):
    from cryptography.fernet import Fernet
    from django.core.cache import cache

    from apps.makerspaces import kiosk_station_services as stations
    from tests.hardware_requests.test_kiosk_online import kiosk_space, make_staff
    patch.setattr(dj, "API_CLIENT_ENC_KEY", Fernet.generate_key().decode("ascii"), raising=False)
    patch.setattr(dj, "EVENT_STATION_PIN_PEPPER", "r32b-independent-station-pepper-32-bytes", raising=False)
    patch.setattr(dj, "CORS_ALLOWED_ORIGINS", [ORIGIN], raising=False)
    cache.clear()
    space = kiosk_space("r32b-" + uuid4().hex[:8])
    staff = make_staff(space)
    station, credential, pin = stations.create_station(space, actor=staff, name="Desk", kind="handover")
    return space, staff, station, credential, pin


def session_ttl(invoke, case, patch):
    _, _, _, credential, pin = kiosk(patch)
    freeze(patch, case.now)
    _station, _credential, _sid, _cookie, expires = invoke(credential.public_token, pin=pin)
    assert expires == case.now + timedelta(seconds=dj.KIOSK_STATION_SESSION_TTL_SECONDS), case.name


def session_post(invoke, case, patch):
    from django.urls import reverse
    from rest_framework.test import APIClient

    from apps.makerspaces import kiosk_station_services as stations
    _, _, _, credential, pin = kiosk(patch)
    freeze(patch, case.now)
    ttl = dj.KIOSK_STATION_SESSION_TTL_SECONDS
    response = APIClient().post(reverse("kiosk-station-session", kwargs={"public_token": credential.public_token}),
                                {"pin": pin}, format="json", HTTP_ORIGIN=ORIGIN, HTTP_X_STATION_CSRF="1")
    assert response.status_code == 201, (case.name, response.status_code, getattr(response, "data", None))
    assert parse_datetime(response.data["session_expires_at"]) == case.now + timedelta(seconds=ttl), case.name
    assert int(response.cookies[stations.COOKIE_NAME]["max-age"]) == ttl, case.name


def lease_clamp(invoke, case, patch):
    _, staff, station, credential, _ = kiosk(patch)
    freeze(patch, case.now)
    lease_ttl = timedelta(seconds=dj.KIOSK_OPERATOR_LEASE_TTL_SECONDS)
    far, _ = invoke(station=station, credential=credential, session_id=uuid4(),
                    session_expires_at=case.now + lease_ttl + timedelta(hours=1), user=staff)
    assert (far.issued_at, far.expires_at) == (case.now, case.now + lease_ttl), case.name
    near, _ = invoke(station=station, credential=credential, session_id=uuid4(),
                     session_expires_at=case.now + lease_ttl - timedelta(minutes=5), user=staff)
    assert near.expires_at == case.now + lease_ttl - timedelta(minutes=5), case.name


def lease_resolve(invoke, case, patch):
    from apps.makerspaces import station_operator_leases as leases
    _, staff, station, credential, _ = kiosk(patch)
    freeze(patch, case.now)
    session_id = uuid4()
    lease, token = leases.issue_lease(station=station, credential=credential, session_id=session_id,
                                      session_expires_at=case.now + timedelta(days=2), user=staff)
    freeze(patch, lease.expires_at - EDGE)
    assert invoke(token, station=station, credential=credential, session_id=session_id, user=staff).pk == lease.pk, case.name
    freeze(patch, lease.expires_at)
    with pytest.raises(leases.LeaseExpired) as refused:
        invoke(token, station=station, credential=credential, session_id=session_id, user=staff)
    assert (refused.value.status_code, refused.value.get_codes()) == (409, "lease_expired")
    with pytest.raises(PermissionDenied) as concealed:
        invoke(token, station=station, credential=credential, session_id=uuid4(), user=staff)
    assert (concealed.value.status_code, concealed.value.get_codes()) == (403, "permission_denied")


def session_expiry(invoke, case, patch):
    from apps.makerspaces import kiosk_station_services as stations
    _, _, _, credential, pin = kiosk(patch)
    freeze(patch, case.now)
    _station, _credential, _sid, cookie, expires = stations.start_session(credential.public_token, pin=pin)
    kwargs = dict(salt=stations.COOKIE_SALT, refusal=stations.STATION_REFUSAL, with_expiry=True)
    freeze(patch, expires)
    assert invoke(credential.public_token, cookie, **kwargs)[3] == expires, case.name
    freeze(patch, expires + EDGE)
    with pytest.raises(PermissionDenied):
        invoke(credential.public_token, cookie, **kwargs)


_K, _L, _S = "makerspaces.kiosk_station_services", "makerspaces.station_operator_leases", "makerspaces.station_sessions"
_CASES = {
    key(_K, "start_session"): session_ttl,
    key("makerspaces.station_views_public", "KioskStationSessionView.post"): session_post,
    key(_L, "issue_lease"): lease_clamp,
    key(_L, "resolve_lease"): lease_resolve,
    key(_S, "resolve_session"): session_expiry,
}
CASES = {name: callable_case(name, run) for name, run in _CASES.items()}
DATABASE_CASES = set(CASES)
