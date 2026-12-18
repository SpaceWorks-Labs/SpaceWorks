"""Tenant-local device, printer and shelf controls for the D07 role matrix."""
from contextlib import contextmanager
from functools import partial
from uuid import uuid4

from tests.census.adapters import d07_sweep_batch14_adapters as adapters
from tests.census.adapters import d07_sweep_batch14_printers as printers


DEVICES = ("admin-device-list", "GET")
LABEL = "admin-label-command-list"
SHELF_CHECK = ("admin-shelf-checks", "POST")
SHELF_LOCATIONS = ("admin-shelf-locations", "GET")
# 1290 sweep: bind the shelf-show command to a calibrated pointer; backend/apps/devices/services_shelf_pointer.py:31-52,89-97
SHELF_SHOW = ("admin-shelf-show", "POST")
CASES = adapters.CASES | printers.CASES | {DEVICES, (LABEL, "GET"), (LABEL, "POST"), SHELF_CHECK,
                                         SHELF_LOCATIONS, SHELF_SHOW}
IO_CASES = {(adapters.ARTIFACT_URL, "GET")} | {case for case in adapters.CASES if case[0] in adapters.WEBHOOKS}


@contextmanager
def io(case):
    from unittest.mock import patch

    if case == (adapters.ARTIFACT_URL, "GET"):
        # 1290 sweep: provide a private download URL at the storage boundary; backend/apps/devices/services_adapter_artifacts.py:216-237
        def sign_download(key, content_type, *, filename):
            from apps.devices.models import AdapterArtifact

            artifact = AdapterArtifact.objects.get(object_key=key)
            assert key.startswith("adapter-artifacts/") and content_type == "image/jpeg"
            assert filename == f"thumbnail-{artifact.pk}.jpg"
            return f"{adapters.DOWNLOAD_ORIGIN}/{key}"

        with patch("apps.machines.service_storage.presigned_download_url", side_effect=sign_download):
            yield
    else:
        # 1290 sweep: resolve only this fixture host and let the real URL policy validate it; backend/apps/devices/services_adapter_webhook.py:57-60,75-79
        import socket
        from tests.census.adapters.d07_factory import public_dns

        original = socket.getaddrinfo

        def resolve(host, port, *args, **kwargs):
            if host == adapters.WEBHOOK_HOST:
                return public_dns(host, port, *args, **kwargs)
            return original(host, port, *args, **kwargs)

        with patch.object(socket, "getaddrinfo", side_effect=resolve):
            yield


def enrolled_device(world, kind):
    # 1290 sweep: create an active tenant device through enrollment and proof of possession; backend/apps/devices/services_identity.py:22-35 and services_enrollment.py:62-132
    from apps.devices import protocol, services_enrollment as enrollment, services_identity as identity
    from apps.ed25519 import encode_key, fingerprint_public_key, generate_keypair, sign_bytes

    device, grant, token = identity.create_device(world.actor, world.space.pk, kind=kind, name=f"D07 {kind}")
    private, public = generate_keypair()
    key = encode_key(public)
    challenge, _expires = enrollment.issue_challenge(grant.pk, token, key)
    message = protocol.enrollment_message(
        enrollment_id=grant.pk, makerspace_id=world.space.pk, device_id=device.pk, purpose=grant.purpose,
        fingerprint=fingerprint_public_key(key), challenge=protocol.b64url_decode(challenge, label="challenge"),
    )
    return enrollment.complete_enrollment(grant.pk, token, key, challenge, encode_key(sign_bytes(message, private)))


def label_control(method, world):
    # 1290 sweep: give the real queue a local printer and a non-empty draft batch; backend/apps/devices/services_label_commands.py:16-49
    from django.db import transaction
    from apps.devices.models import Device
    from apps.devices.services_label_commands import create_label_command
    from tests.devices.helpers_labels import batch_fixture

    device = enrolled_device(world, Device.Kind.LABEL_PRINTER)
    with transaction.atomic():
        batch = batch_fixture(world.space, world.actor, title="D07 label batch", count=1)
    request_id = uuid4()
    if method == "GET":
        row, created = create_label_command(world.actor, batch.pk, device_id=device.pk, request_id=request_id)
        assert created
        return {"pk": batch.pk}, None, row
    return {"pk": batch.pk}, {"device_id": str(device.pk), "request_id": str(request_id)}, batch


def shelf_control(case, world):
    # 1290 sweep: use a real, non-archived inventory location for discovery and the stock walk; backend/apps/devices/services_shelf_check.py:21-56
    from tests.return_helpers import make_product

    if case == SHELF_SHOW:
        # 1290 sweep: reuse the enrolled adapter and saved LED pose for the physical shelf target; backend/apps/devices/services_shelf_pointer.py:89-97
        _, binding, principal = adapters.adapter_binding(adapters.INDICATE, world, enrolled_device)
        _, body, _ = adapters.pointer_control(adapters.INDICATE, "POST", world, binding, principal)
        return {}, body, binding

    product = make_product(world.space, name="D07 shelf tool", storage_location="D07 shelf A")
    if case == SHELF_LOCATIONS:
        return {}, None, product.storage_location
    body = {"scope_label": "D07 shelf walk", "entries": [
        {"location": product.storage_location, "status": "attention", "note": "Count again"},
    ]}
    return {}, body, product.storage_location


def prepare_control(op, world, transport):
    from apps.devices.models import Device
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.d07_sweep_batch07 import _validated_body

    case = op.bare_name, op.method
    with boundary_tenant_write(world.space.pk):
        if case in adapters.CASES:
            bindings, body, witness = adapters.control(case, world, enrolled_device)
        elif case in printers.CASES:
            bindings, body, witness = printers.control(case, world, enrolled_device)
        elif case == DEVICES:
            # 1290 sweep: populate the paginated staff device inventory; backend/apps/devices/views_identity.py:60-72
            bindings, body, witness = {}, None, enrolled_device(world, Device.Kind.GENERIC)
        elif op.bare_name == LABEL:
            bindings, body, witness = label_control(op.method, world)
        else:
            bindings, body, witness = shelf_control(case, world)
    if "<int:makerspace_id>" in op.path:
        bindings["makerspace_id"] = world.space.pk
    constructor = partial(_validated_body, body) if body is not None else None
    return prepare(op, world, transport=transport, values=body, bindings=bindings, constructor=constructor), witness


def assert_control(case, prepared, response, witness):
    if case not in CASES:
        return
    data = response.data
    if case in adapters.CASES:
        adapters.assert_control(case, prepared, data, witness)
    elif case in printers.CASES:
        printers.assert_control(case, prepared, data, witness)
    # 1290 sweep: pair the declared witness with the exact local device, label batch or shelf finding; backend/apps/devices/views_identity.py:64-72, views_labels.py:43-59 and views_shelf.py:54-78
    elif case == DEVICES:
        assert [(str(row["id"]), row["kind"], row["status"]) for row in data["results"]] == [
            (str(witness.pk), witness.kind, "active")]
    elif case == (LABEL, "GET"):
        assert [str(row["id"]) for row in data["results"]] == [str(witness.pk)]
    elif case == (LABEL, "POST"):
        assert (data["batch_id"], str(data["device_id"]), str(data["request_id"]),
                data["item_count_snapshot"], data["command_status"]) == (
            witness.pk, prepared.body["device_id"], prepared.body["request_id"], 1, "queued")
    elif case == SHELF_LOCATIONS:
        assert {row["location"]: row for row in data}[witness] == {"location": witness, "item_count": 1, "covered": False}
    elif case == SHELF_CHECK:
        assert (data["scope_label"], data["ok_count"], data["attention_count"], data["entries"]) == (
            prepared.body["scope_label"], 0, 1, prepared.body["entries"])
    elif case == SHELF_SHOW:
        # 1290 sweep: assert one queued pointer and no pose disclosure; backend/apps/devices/views_shelf.py:29-36
        assert data == {"sent": 1}
