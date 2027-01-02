"""Module, liveness, source-gate and origin-scope gates on staff and enrollment routes."""

from uuid import uuid4

import pytest
from django.test import RequestFactory
from django.urls import resolve, reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.devices import protocol
from apps.devices.models import Device, DeviceEnrollment, DeviceEvent
from apps.ed25519 import encode_key, fingerprint_public_key, generate_keypair, sign_bytes
from apps.makerspaces.models import Makerspace
from apps.makerspaces.origin_scope_routes import request_route_targets
from tests.devices.helpers import create_device, device_space, staff_client
from tests.module_helpers import disable_module
from tests.tenant_migration.source_gate_helpers import close_gate, make_actor

pytestmark = pytest.mark.django_db


def _challenge(grant, client=None, *, public_key=None):
    if public_key is None:
        public_key = encode_key(generate_keypair()[1])
    return (client or APIClient()).post(
        reverse("devices:device-enrollment-challenge", args=[grant["enrollment_id"]]),
        {"token": grant["token"], "public_key": public_key}, format="json",
    )


def test_module_off_refuses_create_and_enrollment_without_writing():
    space = device_space("gate-module")
    _manager, client = staff_client(space, "gate-module-mgr")
    created = create_device(client, space)
    disable_module(space, "devices")
    response = client.post(
        reverse("devices:admin-device-list", args=[space.pk]),
        {"kind": "printer", "name": "Late"}, format="json",
    )
    assert response.status_code == 404 and "devices" in str(response.data)
    assert Device.objects.filter(makerspace=space).count() == 1
    challenge = _challenge(created["enrollment"])
    assert challenge.status_code == 404
    enrollment = DeviceEnrollment.objects.get(pk=created["enrollment"]["enrollment_id"])
    assert enrollment.challenge_digest == ""


@pytest.mark.parametrize("state", ["archived", "importing", "aborted"])
def test_unservable_tenants_refuse_both_enrollment_routes(state):
    space = device_space(f"gate-{state}")
    _manager, client = staff_client(space, f"gate-{state}-mgr")
    created = create_device(client, space)
    if state == "archived":
        Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    else:
        Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=state)
    # An unservable tenant is refused; an importing or aborted one answers 404 like a tenant that is not there.
    assert _challenge(created["enrollment"]).status_code in (400, 403, 404)
    complete = APIClient().post(
        reverse("devices:device-enrollment-complete", args=[created["enrollment"]["enrollment_id"]]),
        {"token": created["enrollment"]["token"], "public_key": encode_key(generate_keypair()[1]),
         "challenge": "A" * 43, "signature": encode_key(b"\0" * 64)}, format="json",
    )
    assert complete.status_code in (400, 403, 404)
    assert Device.objects.get(pk=created["device"]["id"]).status == "pending"


def test_closed_source_gate_refuses_staff_and_enrollment_writes():
    space = device_space("gate-source")
    _manager, client = staff_client(space, "gate-source-mgr")
    created = create_device(client, space)
    close_gate(space, make_actor("gate-source"))
    staff = client.post(
        reverse("devices:admin-device-list", args=[space.pk]),
        {"kind": "printer", "name": "Frozen"}, format="json",
    )
    assert staff.status_code == 423
    assert _challenge(created["enrollment"]).status_code == 423
    assert client.post(reverse("devices:admin-device-revoke", args=[created["device"]["id"]])).status_code == 423
    assert Device.objects.filter(makerspace=space).count() == 1
    assert not DeviceEvent.objects.filter(event_type="revoked").exists()


@pytest.mark.parametrize("token_source", ["wrong", "foreign"])
def test_closed_source_gate_conceals_enrollment_from_other_token_holders(token_source):
    space = device_space("gate-enrollment-target")
    _manager, client = staff_client(space, "gate-enrollment-target-mgr")
    grant = create_device(client, space)["enrollment"]
    token = "wrong-token"
    if token_source == "foreign":
        foreign = device_space("gate-enrollment-foreign")
        _foreign_manager, foreign_client = staff_client(foreign, "gate-enrollment-foreign-mgr")
        token = create_device(foreign_client, foreign)["enrollment"]["token"]
    close_gate(space, make_actor("gate-enrollment-target"))

    anon = APIClient(HTTP_X_REQUEST_ID="enrollment-gate-concealment")
    public_key = encode_key(generate_keypair()[1])
    refused = _challenge({**grant, "token": token}, anon, public_key=public_key)
    missing = _challenge({"enrollment_id": uuid4(), "token": token}, anon, public_key=public_key)
    assert (refused.status_code, refused.json()["code"]) == (403, "enrollment_rejected")
    assert (missing.status_code, missing.json()["code"]) == (403, "enrollment_rejected")
    assert refused.content == missing.content
    assert dict(refused.headers) == dict(missing.headers)


def test_closed_source_gate_refuses_valid_completion_without_consuming_enrollment():
    space = device_space("gate-enrollment-complete")
    _manager, client = staff_client(space, "gate-enrollment-complete-mgr")
    grant = create_device(client, space)["enrollment"]
    private_key, raw_public_key = generate_keypair()
    public_key = encode_key(raw_public_key)
    challenge = _challenge(grant, public_key=public_key)
    assert challenge.status_code == 200, challenge.data
    enrollment = DeviceEnrollment.objects.get(pk=grant["enrollment_id"])
    challenge_value = challenge.data["challenge"]
    message = protocol.enrollment_message(
        enrollment_id=enrollment.pk, makerspace_id=space.pk, device_id=enrollment.device_id,
        purpose=enrollment.purpose, fingerprint=fingerprint_public_key(raw_public_key),
        challenge=protocol.b64url_decode(challenge_value, label="challenge"),
    )
    close_gate(space, make_actor("gate-enrollment-complete"))
    events = DeviceEvent.objects.filter(makerspace=space)
    event_ids = set(events.values_list("pk", flat=True))

    refused = APIClient().post(
        reverse("devices:device-enrollment-complete", args=[enrollment.pk]),
        {"token": grant["token"], "public_key": public_key, "challenge": challenge_value,
         "signature": encode_key(sign_bytes(message, private_key))}, format="json",
    )
    assert (refused.status_code, refused.json()["code"]) == (423, "tenant_migration_quiesced")
    enrollment.refresh_from_db()
    assert enrollment.is_open(timezone.now())
    assert enrollment.used_at is None
    device = Device.objects.get(pk=enrollment.device_id)
    assert (device.status, device.key_version) == (Device.Status.PENDING, 0)
    assert set(events.values_list("pk", flat=True)) == event_ids


@pytest.mark.parametrize("signature", [None, "invalid-wire-encoding"])
def test_closed_source_gate_matches_missing_enrollment_validation(signature):
    space = device_space("gate-enrollment-invalid")
    _manager, client = staff_client(space, "gate-enrollment-invalid-mgr")
    grant = create_device(client, space)["enrollment"]
    close_gate(space, make_actor("gate-enrollment-invalid"))
    anon = APIClient(HTTP_X_REQUEST_ID="enrollment-gate-validation")
    body = {"token": "wrong-token", "public_key": encode_key(generate_keypair()[1]),
            "challenge": protocol.b64url_encode(bytes(32))}
    if signature is not None:
        body["signature"] = signature

    route = "devices:device-enrollment-complete"
    refused = anon.post(reverse(route, args=[grant["enrollment_id"]]), body, format="json")
    missing = anon.post(reverse(route, args=[uuid4()]), body, format="json")
    assert refused.status_code == missing.status_code == 400
    if signature is None:
        assert refused.data["signature"][0].code == "required"
    else:
        assert refused.json()["code"] == "invalid"
    assert refused.content == missing.content
    assert dict(refused.headers) == dict(missing.headers)


def test_object_routes_resolve_their_tenant_from_pk():
    space = device_space("gate-origin")
    _manager, client = staff_client(space, "gate-origin-mgr")
    created = create_device(client, space)
    for name, pk in (
        ("devices:admin-device-detail", created["device"]["id"]),
        ("devices:admin-device-revoke", created["device"]["id"]),
        ("devices:admin-device-enrollment-create", created["device"]["id"]),
        ("devices:device-enrollment-challenge", created["enrollment"]["enrollment_id"]),
        ("devices:device-enrollment-complete", created["enrollment"]["enrollment_id"]),
    ):
        request = RequestFactory().post(reverse(name, args=[pk]))
        request.resolver_match = resolve(request.path_info)
        _url, targets, invalid, recognized = request_route_targets(request)
        assert (targets, invalid, recognized) == ({space.pk}, False, True), name


def test_completion_after_revocation_of_the_enrollment_is_gone():
    space = device_space("gate-revoked-enrollment")
    _manager, client = staff_client(space, "gate-revoked-mgr")
    created = create_device(client, space)
    client.post(reverse("devices:admin-device-enrollment-create", args=[created["device"]["id"]]))
    assert _challenge(created["enrollment"]).status_code == 410
    fresh = DeviceEnrollment.objects.get(device_id=created["device"]["id"], revoked_at__isnull=True)
    assert fresh.purpose == "enroll"
