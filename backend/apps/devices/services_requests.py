"""Signed-request admission (atomic nonce claim) and the heartbeat mutation.

PostgreSQL uniqueness is the replay authority, not a cache: the nonce is INSERTed only
after the signature verifies (an invalid signature consumes nothing) and under the
Device row lock, so two concurrent valid requests carrying one nonce cannot both win.
The heartbeat re-takes the makerspace-first locks because revocation, rotation or a
module uninstall can commit between authentication and the view.
"""

from django.utils.translation import gettext
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied

from apps.core.lock_order import lock_makerspace_rows
from apps.devices import protocol
from apps.devices.models import Device, DeviceRequestNonce
from apps.devices.principal import DevicePrincipal
from apps.devices.report_replay import resolve_report_replay
from apps.devices.services_events import EventType, record_device_event
from apps.devices.services_locks import MODULE_KEY, lock_tenant
from apps.devices.services_offline import record_activity_locked
from apps.ed25519 import Ed25519Error, verify_bytes
from apps.makerspaces.guards import require_module


def claim_signed_request(*, device_id, makerspace_id, key_version, nonce, message, signature, now):
    with transaction.atomic():
        # Nonces are transport security records. Keep source and module admission
        # under the tenant row lock without joining the PII write fence.
        makerspace = lock_makerspace_rows(
            (makerspace_id,), role="write", no_key=True, pii_tenants=(),
        ).get()
        require_module(makerspace, MODULE_KEY)
        device = Device.objects.select_for_update().get(pk=device_id, makerspace=makerspace)
        _assert_current(device, key_version)
        try:
            raw_key = protocol.b64_decode(device.public_key, label="public key", length=32)
            verify_bytes(message, signature, raw_key)
        except (protocol.ProtocolError, Ed25519Error) as exc:
            raise AuthenticationFailed(gettext("Invalid device signature.")) from exc
        try:
            with transaction.atomic():
                DeviceRequestNonce.objects.create(
                    device=device, key_version=key_version,
                    nonce_digest=protocol.sha256_hex(nonce.encode("ascii")),
                    claimed_at=now,
                    expires_at=now + timedelta(seconds=settings.DEVICE_NONCE_TTL_SECONDS),
                )
        except IntegrityError:
            # Signature validation already succeeded. A nonce reserves transport
            # admission only, so there is no domain receipt or domain validation.
            resolve_report_replay(current=lambda _rechecking: None, replay=lambda receipt: receipt,
                                  validate=lambda: None, reserved=lambda: False, recovering=True,
                                  refusal=lambda: AuthenticationFailed(gettext("Replayed device request.")))
    return DevicePrincipal.from_device(device)


def record_heartbeat(principal, *, now, serializer=None):
    with transaction.atomic():
        makerspace = lock_tenant(principal.makerspace_id)
        device = Device.objects.select_for_update().filter(pk=principal.device_id, makerspace=makerspace).first()
        if device is None or device.status != Device.Status.ACTIVE or device.key_version != principal.key_version:
            raise PermissionDenied(gettext("Device authorization is no longer active."))
        if serializer is not None:
            serializer.is_valid(raise_exception=True)
        record_activity_locked(makerspace, device, now=now)
        record_device_event(makerspace, device, EventType.HEARTBEAT)
    return device


def _assert_current(device, key_version):
    if (
        device.status != Device.Status.ACTIVE
        or device.key_version != key_version
        or not device.public_key
    ):
        raise AuthenticationFailed(gettext("Device authorization is not active."))
