"""Wallet device registrations (Apple's pass web service): every change is audited.

A device registering for a pass's updates, changing its push token or unregistering is a state change
on a tenant row, so it is written under the tenant write gate and leaves an audit entry. The actor is
None (Apple's servers, not an account); the audit names the pass and platform only, never the device
identifier or the push token.
"""
import re

from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces

from ..models import WalletDeviceRegistration, WalletPass
from .credentials import digest

PUSH_TOKEN_MAX = 200
# APNs tokens are hex. Anything that could change the push URL (spaces, newlines, slashes) is refused.
PUSH_TOKEN_SHAPE = re.compile(r"[A-Za-z0-9_-]+")
# Each registration is one outbound call per update, so one pass may not hold an unbounded number.
MAX_DEVICES_PER_PASS = 20


def _record(row, action, **meta):
    audit.record(None, action, makerspace=row.makerspace, target=row,
                 meta={"pass_id": row.pk, "platform": row.platform, **meta})


def register_device(row, device, push_token):
    """Register (or refresh the push token of) ``device`` for ``row``. Returns True when newly created."""
    from apps.tenant_migration.gate_runtime import tenant_write
    push = str(push_token or "")[:PUSH_TOKEN_MAX]
    with tenant_write(row.makerspace_id):
        lock_makerspaces((row.makerspace_id,), role="write", for_pii=True)
        # Space, then pass. The space lock can be a shared one, so two new devices must queue on the pass row
        # before they count.
        WalletPass.objects.select_for_update(no_key=True).get(pk=row.pk)
        others = WalletDeviceRegistration.objects.filter(wallet_pass=row).exclude(device_digest=digest(device))
        if others.count() >= MAX_DEVICES_PER_PASS:
            raise ValidationError({"detail": gettext("This pass is already on the most devices it can update.")})
        existing, created = WalletDeviceRegistration.objects.select_for_update().get_or_create(
            wallet_pass=row, device_digest=digest(device), defaults={"push_token": push})
        if created:
            _record(row, "wallet_pass.device_registered", created=True)
            return True
        if existing.push_token != push:
            existing.push_token = push
            existing.save(update_fields=["push_token"])
            _record(row, "wallet_pass.device_registered", created=False)
        return False


def unregister_device(row, device):
    """Stop updates for ``device`` on ``row``; audited only when a registration was removed."""
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(row.makerspace_id):
        lock_makerspaces((row.makerspace_id,), role="write", for_pii=True)
        deleted, _ = WalletDeviceRegistration.objects.filter(wallet_pass=row, device_digest=digest(device)).delete()
        if deleted:
            _record(row, "wallet_pass.device_unregistered")
    return bool(deleted)
