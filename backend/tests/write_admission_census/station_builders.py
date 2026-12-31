"""Kiosk station commands: their own cookie, headers and operator lease, as the kiosk tests set them up."""

from functools import partial
from uuid import uuid4

from cryptography.fernet import Fernet
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

ORIGIN = "http://localhost:5000"
KIOSK_CASES = {
    ("kiosk-station-session", "POST"): 201,
    ("kiosk-station-session", "DELETE"): 204,
    ("kiosk-station-operator-lease", "POST"): 201,
    ("kiosk-station-operator-lease", "DELETE"): 204,
    ("kiosk-station-work-package", "POST"): 200,
    ("kiosk-station-evidence-prepare", "POST"): 201,
    ("kiosk-station-command-online", "POST"): 200,
    ("kiosk-replay-prepare", "POST"): 200,
    ("kiosk-replay-execute", "POST"): 200,
}


def kiosk_request(key, settings, monkeypatch):
    """Return (actor, path, body, tenant_id, send, status) for one kiosk route."""
    from apps.makerspaces import kiosk_station_services as stations
    from apps.makerspaces import station_operator_leases as leases
    from tests.events.checkin_helpers import make_staff
    from tests.hardware_requests.test_kiosk_online import kiosk_space
    from tests.return_helpers import check_in_borrower, make_accepted_request, make_box, make_product

    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    settings.EVENT_STATION_PIN_PEPPER = "test-only-independent-station-pepper"
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    cache.clear()

    def presign(object_key, mime, *, max_bytes, exact_bytes=None):
        return {"url": "http://storage.test/upload", "fields": {"key": f"staging/{object_key}", "Content-Type": mime}}

    monkeypatch.setattr("apps.evidence.services_upload.presigned_upload", presign)
    monkeypatch.setattr("apps.hardware_requests.replay_prepare.presigned_upload", presign)

    name, method = key
    space = kiosk_space("admission-kiosk")
    user = make_staff(space)
    station, credential, pin = stations.create_station(space, actor=user, name="Race desk", kind="handover")
    kwargs = {"public_token": credential.public_token}
    headers = {"HTTP_ORIGIN": ORIGIN, "HTTP_X_STATION_CSRF": "1"}
    client = APIClient()
    status = KIOSK_CASES[key]
    body, actor = {}, None

    if key != ("kiosk-station-session", "POST"):
        station, credential, session_id, cookie, expires = stations.start_session(credential.public_token, pin=pin)
        client.cookies[stations.COOKIE_NAME] = cookie
    if name not in {"kiosk-station-session"}:
        actor = user
        client.force_authenticate(user)
    if name not in {"kiosk-station-session"} and key != ("kiosk-station-operator-lease", "POST"):
        _lease, token = leases.issue_lease(station=station, credential=credential, session_id=session_id,
                                           session_expires_at=expires, user=user)
        headers["HTTP_X_KIOSK_OPERATOR_LEASE"] = token

    if key == ("kiosk-station-session", "POST"):
        body = {"pin": pin}
    elif name in {"kiosk-station-work-package", "kiosk-station-command-online",
                  "kiosk-replay-prepare", "kiosk-replay-execute"}:
        product = make_product(space)
        accepted = make_accepted_request(space, product, 1)
        # A real acceptance reserves the accepted quantity; mirror it (see replay_helpers.replay_env).
        product.available_quantity -= 1
        product.reserved_quantity += 1
        product.save(update_fields=["available_quantity", "reserved_quantity", "updated_at"])
        box = make_box(space)
        check_in_borrower(space, accepted.requester)
        assignment = {"request_id": accepted.pk, "box_code": box.code}
        if name == "kiosk-station-work-package":
            body = {"kind": "reviewed_request", "id": accepted.pk}
        elif name == "kiosk-station-command-online":
            body = {"version": 1, "kind": "assign_box", "payload": assignment}
        else:
            body = {"client_command_id": str(uuid4()), "aggregate_id": str(uuid4()), "sequence": 1,
                    "kind": "assign_box", "version": 1, "client_created_at": timezone.now().isoformat(),
                    "payload": assignment}
    elif name == "kiosk-station-evidence-prepare":
        body = {"evidence_type": "issue", "content_type": "image/jpeg", "size_bytes": 123}

    if name == "kiosk-replay-execute":
        prepared = client.post(reverse("kiosk-replay-prepare", kwargs=kwargs), body, format="json", **headers)
        assert prepared.status_code == 200, prepared.content
        kwargs = {**kwargs, "client_command_id": body["client_command_id"]}
    path = reverse(name, kwargs=kwargs)
    if method == "DELETE":
        dispatch = partial(client.delete, path, **headers)
    else:
        dispatch = partial(client.post, path, body, format="json", **headers)
    return actor, path, body, space.pk, dispatch, status
