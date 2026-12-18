"""Read-only device admission for locked requests."""

import hmac

from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from apps.devices import protocol
from apps.devices.authentication import _positive, _uuid, raw_request_target
from apps.devices.errors import EnrollmentRejected
from apps.devices.label_access import prints_labels
from apps.devices.models import Device, DeviceEnrollment, DeviceRequestNonce, LabelPrintCommand
from apps.devices.principal import DevicePrincipal
from apps.devices.serializers_identity import ChallengeRequestSerializer, CompleteRequestSerializer
from apps.devices.services_enrollment import _public_key
from apps.devices.services_requests import _assert_current
from apps.ed25519 import Ed25519Error, verify_bytes


def _enrollment_serializer(view):
    if view.request.resolver_match.url_name == "device-enrollment-complete":
        return CompleteRequestSerializer(data=view.request.data)
    return ChallengeRequestSerializer(data=view.request.data)


def admits_locked_enrollment(view, targets):
    if len(targets) != 1:
        return False
    serializer = _enrollment_serializer(view)
    if not serializer.is_valid():
        return False
    try:
        digest = protocol.sha256_hex(serializer.validated_data["token"].encode("utf-8"))
    except UnicodeEncodeError:
        return False
    row = DeviceEnrollment.objects.filter(pk=view.kwargs["pk"], makerspace_id=targets[0]).first()
    return row is not None and hmac.compare_digest(row.token_digest, digest) and row.is_open(timezone.now())


def refuse_missing_enrollment(view):
    serializer = _enrollment_serializer(view)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    # The normal service validates these encodings before looking up the enrollment.
    _public_key(data["public_key"])
    if isinstance(serializer, CompleteRequestSerializer):
        try:
            protocol.b64url_decode(data["challenge"], label="challenge", min_length=32, max_length=32)
            protocol.b64_decode(data["signature"], label="signature", length=64)
        except protocol.ProtocolError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
    raise EnrollmentRejected()


def admits_locked_device(view, targets):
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
        if request.resolver_match.view_name == "devices:device-heartbeat":
            return True
        return prints_labels(device) and LabelPrintCommand.objects.filter(
            pk=view.kwargs["pk"], device=device, makerspace_id=makerspace_id,
        ).exists()
    except (APIException, Http404, protocol.ProtocolError, Ed25519Error):
        return False
