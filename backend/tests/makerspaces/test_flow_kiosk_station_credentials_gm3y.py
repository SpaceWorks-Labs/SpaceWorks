"""GAP-MEMBER3C (1150, 1169): the kiosk Station credential routes that end things, over HTTP.

`DELETE .../session/` ends a Station session and `DELETE .../operator-lease/` signs the operator out. Both are bound to
the Station cookie, the exact origin and (for the lease) the signed lease and its owner, and every refusal is the same
uniform 403: a foreign station, an unknown token, a replayed cookie and a closed session cannot be told apart.
"""
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.kiosk_station_services import COOKIE_NAME
from apps.makerspaces.models import Station, StationOperatorLease, StationSessionRevocation
from tests.events.checkin_helpers import client_for
from tests.makerspaces.test_kiosk_stations import HEADERS, create, kiosk_settings, kiosk_space, lease_url, start  # noqa: F401
from tests.account_split.sweep_g1_helpers import event_staff as make_staff

pytestmark = pytest.mark.django_db
LEASE = "HTTP_X_KIOSK_OPERATOR_LEASE"
STATION = "Invalid station request."
LEASE_NO = "Invalid operator lease."


def _detail(response):
    return response.json().get("detail")


def _session_url(token):
    return reverse("kiosk-station-session", kwargs={"public_token": token})


def _signed_in(slug):
    space = kiosk_space(slug)
    staff = make_staff(space)
    payload = create(staff, space).data
    client, started = start(payload)
    assert started.status_code == 201
    client.force_authenticate(staff)
    issued = client.post(lease_url(payload), **HEADERS)
    assert issued.status_code == 201
    return space, staff, payload, client, issued.data["lease_token"]


def _revoked(lease_id):
    return AuditLog.objects.filter(action="kiosk.operator_lease_revoked", meta__operator_lease_id=str(lease_id)).count()


def test_operator_sign_out_revokes_the_lease_once_and_a_second_sign_out_is_the_uniform_403():
    space, staff, payload, client, token = _signed_in("gm3y-lease-a")
    lease = StationOperatorLease.objects.get()
    assert lease.revoked_at is None
    out = client.delete(lease_url(payload), **HEADERS, **{LEASE: token})
    assert out.status_code == 204 and out["Cache-Control"] == "private, no-store"
    lease.refresh_from_db()
    assert lease.revoked_at is not None and _revoked(lease.pk) == 1
    again = client.delete(lease_url(payload), **HEADERS, **{LEASE: token})
    assert again.status_code == 403 and _detail(again) == LEASE_NO and _revoked(lease.pk) == 1
    # the Station session itself is still alive: a new lease can be issued
    assert client.post(lease_url(payload), **HEADERS).status_code == 201


def test_a_lease_is_refused_when_it_is_missing_garbled_anothers_or_the_cookie_is_missing_and_nothing_is_revoked():
    space, staff, payload, client, token = _signed_in("gm3y-lease-b")
    lease = StationOperatorLease.objects.get()
    colleague = make_staff(space, username="gm3y-lease-colleague")
    other = APIClient()
    other.cookies[COOKIE_NAME] = client.cookies[COOKIE_NAME].value
    other.force_authenticate(colleague)
    no_cookie = APIClient()
    no_cookie.force_authenticate(staff)
    anonymous = APIClient()
    anonymous.cookies[COOKIE_NAME] = client.cookies[COOKIE_NAME].value
    for who, probe, text in (
            ("no header", client.delete(lease_url(payload), **HEADERS), LEASE_NO),
            ("garbled", client.delete(lease_url(payload), **HEADERS, **{LEASE: "x"}), LEASE_NO),
            ("another person", other.delete(lease_url(payload), **HEADERS, **{LEASE: token}), LEASE_NO),
            ("no station cookie", no_cookie.delete(lease_url(payload), **HEADERS, **{LEASE: token}), STATION),
            ("wrong origin", client.delete(lease_url(payload), HTTP_ORIGIN="http://evil.example", **{LEASE: token}), STATION)):
        assert probe.status_code == 403 and _detail(probe) == text, who
    assert anonymous.delete(lease_url(payload), **HEADERS, **{LEASE: token}).status_code == 401
    lease.refresh_from_db()
    assert lease.revoked_at is None and _revoked(lease.pk) == 0


def test_a_foreign_station_is_refused_and_an_unknown_token_is_not_found_on_both_deletes():
    space, staff, payload, client, token = _signed_in("gm3y-lease-c")
    _space2, _staff2, other_payload, other_client, _other_token = _signed_in("gm3y-lease-d")
    ghost = {"public_token": str(uuid4())}
    # A signed-in delete of the lease names an unknown address as missing (decisions 593, 625, 733, 1204, 1236).
    # Ending the session takes the station cookie alone, so it gives its one refusal for every address.
    for url_for, nowhere in ((lease_url, (404, "Not found.")),
                             (lambda p: _session_url(p["public_token"]), (403, STATION))):
        foreign = client.delete(url_for(other_payload), **HEADERS, **{LEASE: token})
        unknown = client.delete(url_for(ghost), **HEADERS, **{LEASE: token})
        assert (foreign.status_code, _detail(foreign)) == (403, STATION)
        assert (unknown.status_code, _detail(unknown)) == nowhere
    assert StationOperatorLease.objects.filter(revoked_at__isnull=False).count() == 0
    assert StationSessionRevocation.objects.count() == 0


def test_a_closed_session_refuses_both_deletes_and_a_disabled_station_cannot_be_signed_out_of():
    space, staff, payload, client, token = _signed_in("gm3y-close-a")
    copied = client.cookies[COOKIE_NAME].value
    assert client.delete(_session_url(payload["public_token"]), **HEADERS).status_code == 204
    assert StationSessionRevocation.objects.count() == 1
    lease = StationOperatorLease.objects.get()
    assert lease.revoked_at is not None
    replay = APIClient()
    replay.cookies[COOKIE_NAME] = copied
    replay.force_authenticate(staff)
    for probe in (replay.delete(_session_url(payload["public_token"]), **HEADERS),
                  replay.delete(lease_url(payload), **HEADERS, **{LEASE: token})):
        assert probe.status_code == 403 and _detail(probe) == STATION
    assert StationSessionRevocation.objects.count() == 1
    # a second live session on a station that is then disabled
    _, started = start(payload)
    again = APIClient()
    again.cookies[COOKIE_NAME] = started.cookies[COOKIE_NAME].value
    detail = reverse("admin-kiosk-station-detail", kwargs={"pk": payload["id"]})
    assert client_for(staff).delete(detail).status_code == 200
    assert Station.objects.get(pk=payload["id"]).credential.is_enabled is False
    gone = again.delete(_session_url(payload["public_token"]), **HEADERS)
    assert gone.status_code == 403 and _detail(gone) == STATION
    assert StationSessionRevocation.objects.count() == 1


def test_session_delete_needs_the_exact_origin_and_the_station_cookie():
    space, staff, payload, client, token = _signed_in("gm3y-sess-origin")
    bare = APIClient()
    for probe in (bare.delete(_session_url(payload["public_token"]), **HEADERS),
                  client.delete(_session_url(payload["public_token"]), HTTP_ORIGIN="http://evil.example")):
        assert probe.status_code == 403 and _detail(probe) == STATION
    assert StationSessionRevocation.objects.count() == 0
    assert client.delete(_session_url(payload["public_token"]), **HEADERS).status_code == 204
