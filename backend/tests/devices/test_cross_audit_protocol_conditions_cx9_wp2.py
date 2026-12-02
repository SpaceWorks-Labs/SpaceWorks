"""CX9 WP2: exact signed-protocol refusal, key replacement and nonce race contracts."""
from concurrent.futures import wait
from threading import Barrier
from unittest.mock import patch

import pytest
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
from django.db import close_old_connections, connection, connections
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.devices.models import Device, DeviceEvent, DeviceRequestNonce
from tests.devices.helpers import (HEARTBEAT, active_device, create_device, device_space, enroll,
                                  heartbeat, signed_headers, staff_client)
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]


def snapshot():
    return [list(model.objects.order_by("pk").values()) for model in (Device, DeviceEvent, DeviceRequestNonce, AuditLog)]


@pytest.mark.parametrize("offset,allowed", [(-301, False), (-300, True), (300, True), (301, False)])
def test_signature_skew_is_inclusive_at_both_exact_endpoints(offset, allowed, settings):
    settings.DEVICE_SIGNATURE_MAX_SKEW_SECONDS = 300
    _, _, _, device_id, key = active_device("wp2-skew")
    before = snapshot()
    now = 1900000000
    headers = signed_headers(device_id, 1, key, timestamp=now + offset)
    with patch("apps.devices.authentication.time.time", return_value=now):
        response = heartbeat(headers)
    assert response_pair(response) == ((200, None) if allowed else (401, "authentication_failed"))
    if allowed:
        assert DeviceEvent.objects.filter(device_id=device_id, event_type="heartbeat").count() == 1
        assert DeviceRequestNonce.objects.filter(device_id=device_id).count() == 1
        assert AuditLog.objects.filter(action="devices.heartbeat_received").count() == 1
    else:
        assert snapshot() == before


@pytest.mark.parametrize("mutation", ["body", "target", "key_version", "signature", "missing_target"])
def test_bad_signature_cannot_consume_the_nonce_that_a_valid_retry_needs(mutation):
    _, _, _, device_id, key = active_device("wp2-bad-signature")
    good = signed_headers(device_id, 1, key)
    bad = dict(good)
    if mutation == "key_version":
        bad["HTTP_X_DEVICE_KEY_VERSION"] = "2"
    elif mutation == "signature":
        bad["HTTP_X_DEVICE_SIGNATURE"] = "AAAA"
    elif mutation == "target":
        bad["REQUEST_URI"] = HEARTBEAT + "?other=1"
    elif mutation == "missing_target":
        bad.pop("REQUEST_URI")
    before = snapshot()
    with no_domain_writes():
        if mutation == "body":
            response = APIClient().post(HEARTBEAT, b'{"unexpected":true}', content_type="application/json", **bad)
        else:
            response = heartbeat(bad)
    assert response_pair(response) == (401, "authentication_failed")
    assert snapshot() == before
    accepted = heartbeat(good)
    assert response_pair(accepted) == (200, None)
    assert DeviceRequestNonce.objects.filter(device_id=device_id).count() == 1
    assert DeviceEvent.objects.filter(device_id=device_id, event_type="heartbeat").count() == 1
    before = snapshot()
    with no_domain_writes():
        replay = heartbeat(good)
    assert response_pair(replay) == (401, "authentication_failed")
    assert snapshot() == before
    assert AuditLog.objects.filter(action="devices.heartbeat_received").count() == 1


@pytest.mark.parametrize("remaining,allowed", [(-1, False), (0, False), (1, True)])
def test_enrollment_token_expiry_is_exclusive_and_refusal_keeps_the_challenge_blank(remaining, allowed, monkeypatch):
    from datetime import timedelta
    from django.utils import timezone
    from apps.devices.models import DeviceEnrollment
    from apps.ed25519 import encode_key, generate_keypair
    space = device_space("wp2-enrollment-clock")
    _, client = staff_client(space, "wp2-enrollment-manager")
    created = create_device(client, space)
    grant = created["enrollment"]
    now = timezone.now()
    DeviceEnrollment.objects.filter(pk=grant["enrollment_id"]).update(expires_at=now + timedelta(microseconds=remaining))
    monkeypatch.setattr(timezone, "now", lambda: now)
    before = list(DeviceEnrollment.objects.values())
    response = APIClient().post(reverse("devices:device-enrollment-challenge", args=[grant["enrollment_id"]]),
        {"token": grant["token"], "public_key": encode_key(generate_keypair()[1])}, format="json")
    assert response_pair(response) == ((200, None) if allowed else (410, "enrollment_gone"))
    row = DeviceEnrollment.objects.get(pk=grant["enrollment_id"])
    if allowed:
        assert len(row.challenge_digest) == 64
    else:
        assert row.challenge_digest == ""
        assert list(DeviceEnrollment.objects.values()) == before


def test_valid_ed25519_proof_is_never_staff_authority():
    _, _, _, device_id, private = active_device("wp2-principal")
    url = reverse("devices:admin-device-detail", args=[device_id])
    headers = signed_headers(device_id, 1, private, target=url, method="GET")
    before = snapshot()
    with no_domain_writes():
        response = APIClient().get(url, **headers)
    assert response_pair(response) == (401, "not_authenticated")
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ["space_manager", "inventory_manager", "machine_manager", "event_manager",
    "booking_manager", "handover", "technician", "shop_manager", "fundraising", "member"])
def test_device_administration_has_exact_read_authority_for_every_fixed_role(native, role):
    from tests.fixed_roles.helpers import staff_account
    from tests.machines.route_support_cx11b_g2 import personal
    from tests.modules.switch_matrix_object_helpers import client_for
    space, _, _, device_id, _ = active_device("wp2-device-roles")
    actor = staff_account(space, "wp2-device-" + role, role)
    client = personal(actor, space, native) if role == "member" else client_for(actor, space, native)
    before = snapshot()
    with no_domain_writes():
        response = client.get(reverse("devices:admin-device-detail", args=[device_id]))
    # 593(1): same-space standing without MANAGE_DEVICES is refused 403 (gate_local_action); no-standing stays 404.
    # 733: the object 403 needs STAFF standing; a community member on the web is concealed with the 404 (native keeps the route-level 403).
    expected = (200, None) if role == "space_manager" else (
        (404, "not_found") if role == "member" and not native else (403, "permission_denied"))
    assert response_pair(response) == expected, response.data
    if role == "space_manager":
        assert (response.data["id"], response.data["status"]) == (device_id, "active")
    assert snapshot() == before


def test_key_rotation_rejects_the_old_key_and_preserves_exact_new_version_audits():
    space, _, client, device_id, old_key = active_device("wp2-rotation")
    grant = client.post(reverse("devices:admin-device-enrollment-create", args=[device_id]), {}, format="json")
    assert response_pair(grant) == (201, None)
    assert grant.data["purpose"] == "rotate"
    activated, new_key, public = enroll(grant.data)
    assert response_pair(activated) == (200, None)
    before = snapshot()
    with no_domain_writes():
        refused = heartbeat(signed_headers(device_id, 1, old_key))
    assert response_pair(refused) == (401, "authentication_failed")
    assert snapshot() == before
    accepted = heartbeat(signed_headers(device_id, 2, new_key))
    assert response_pair(accepted) == (200, None)
    device = Device.objects.get(pk=device_id)
    assert (device.status, device.key_version, device.public_key) == ("active", 2, public)
    assert list(DeviceRequestNonce.objects.filter(device=device).values_list("key_version", flat=True)) == [2]
    assert AuditLog.objects.filter(makerspace=space, action="devices.rotated").count() == 1
    audit = AuditLog.objects.get(makerspace=space, action="devices.heartbeat_received")
    assert (audit.actor_id, audit.meta["device_key_version"]) == (None, 2)


def test_label_only_enrollment_and_heartbeat_do_not_require_machine_modules():
    space = device_space("wp2-label-only")
    space.enabled_modules = [key for key in space.enabled_modules if key not in {"machines", "machine_service"}]
    space.save(update_fields=["enabled_modules"])
    _, client = staff_client(space, "wp2-label-manager")
    created = create_device(client, space, kind="label_printer", name="ملصقات 🏷")
    response, private, _ = enroll(created["enrollment"])
    assert response_pair(response) == (200, None)
    device_id = created["device"]["id"]
    assert response_pair(heartbeat(signed_headers(device_id, 1, private))) == (200, None)
    assert (Device.objects.get(pk=device_id).kind, Device.objects.get(pk=device_id).name) == ("label_printer", "ملصقات 🏷")
    assert DeviceEvent.objects.filter(device_id=device_id, event_type="heartbeat").count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_same_nonce_has_one_exact_authentication_refusal_and_one_audit():
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    _, _, _, device_id, private = active_device("wp2-nonce-race")
    headers = signed_headers(device_id, 1, private)
    barrier = Barrier(2)

    def worker():
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            barrier.wait(timeout=10)
            return response_pair(heartbeat(headers))
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker) for _ in range(2)]
        _, pending = wait(futures, timeout=25)
        assert pending == set()
        results = [future.result(timeout=1) for future in futures]
    assert sorted(results) == [(200, None), (401, "authentication_failed")]
    assert DeviceRequestNonce.objects.filter(device_id=device_id).count() == 1
    assert DeviceEvent.objects.filter(device_id=device_id, event_type="heartbeat").count() == 1
    assert AuditLog.objects.filter(action="devices.heartbeat_received").count() == 1
