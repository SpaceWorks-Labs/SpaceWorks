"""Read-only device admission for a frozen label result."""

from django.http import Http404
from rest_framework.exceptions import APIException

from apps.devices import protocol
from apps.devices.authentication import _positive, _uuid, raw_request_target
from apps.devices.label_access import prints_labels
from apps.devices.models import Device, DeviceRequestNonce, LabelPrintCommand
from apps.devices.principal import DevicePrincipal
from apps.devices.services_requests import _assert_current
from apps.ed25519 import Ed25519Error, verify_bytes


def admits_locked_label_result(view, targets):
    request = view.request
    makerspace_id = getattr(request, "selected_makerspace_id", None)
    if makerspace_id is None or tuple(targets) != (makerspace_id,):
        return False

    # DeviceAuthentication already checked the wire format and timestamp before
    # the gate raised. Verify possession and reject spent nonces without writing.
    headers = request.headers
    try:
        device_id = _uuid(headers.get("X-Device-Id"))
        device = Device.objects.filter(pk=device_id, makerspace_id=makerspace_id).first()
        if device is None:
            return False
        key_version = _positive(headers.get("X-Device-Key-Version"), "key version")
        _assert_current(device, key_version)
        nonce = protocol.canonical_nonce(headers.get("X-Device-Nonce"))
        message = protocol.request_message(
            method=request.method, raw_target=raw_request_target(request._request),
            timestamp=headers.get("X-Device-Timestamp"), nonce=nonce, body=request._request.body,
        )
        signature = protocol.b64_decode(headers.get("X-Device-Signature"), label="signature", length=64)
        public_key = protocol.b64_decode(device.public_key, label="public key", length=32)
        verify_bytes(message, signature, public_key)
        if DeviceRequestNonce.objects.filter(
            device=device, key_version=key_version, nonce_digest=protocol.sha256_hex(nonce.encode("ascii")),
        ).exists():
            return False
        request.user = DevicePrincipal.from_device(device)
        view.check_permissions(request)
        return prints_labels(device) and LabelPrintCommand.objects.filter(
            pk=view.kwargs["pk"], device=device, makerspace_id=makerspace_id,
        ).exists()
    except (APIException, Http404, protocol.ProtocolError, Ed25519Error):
        return False
