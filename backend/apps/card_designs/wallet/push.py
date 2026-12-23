"""Publish a pass's new content, then tell the wallets.

The new content tag is committed BEFORE any push, so a device that asks the moment it is
woken gets the new pass. Delivery is recorded separately: each Apple device on its own,
retried by the sweep at most `MAX_PUSH_ATTEMPTS` times. A newer publish supersedes the
results of an older push.
"""
import logging

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces

from ..models import WalletDeviceRegistration, WalletPass
from .content import content_digest

logger = logging.getLogger(__name__)
MAX_PUSH_ATTEMPTS = 5


@transaction.atomic
def publish(row, content):
    """Make ``content`` the served version -> the new generation."""
    lock_makerspaces((row.makerspace_id,), role="write")
    now = timezone.now()
    # `last_push_failed_at` doubles as "delivery outstanding": set now, cleared on success,
    # so a worker that dies mid-push is still retried.
    WalletPass.objects.filter(pk=row.pk).update(
        generation=F("generation") + 1, last_updated_at=now, content_digest=content_digest(content),
        push_attempts=0, last_push_failed_at=now)
    WalletDeviceRegistration.objects.filter(wallet_pass_id=row.pk).update(push_pending=True)
    return WalletPass.objects.values_list("generation", flat=True).get(pk=row.pk)


def deliver(row, content, generation):
    """Push once -> True when nothing is left waiting."""
    result, sent = None, False
    try:
        if row.platform == "apple":
            from .apple_push import notify
            result = notify(row)
            sent = result is None or not result.failed
        else:
            from .google import push_update
            sent = bool(push_update(row, content))
    except Exception:
        logger.warning("wallet_pass_update_failed", extra={"pass_id": row.pk})
    return _record(row, generation, result, sent)


@transaction.atomic
def _record(row, generation, result, sent):
    lock_makerspaces((row.makerspace_id,), role="write")
    current = WalletPass.objects.select_for_update().get(pk=row.pk)
    if current.generation != generation:
        return False  # a newer publish marked every device again; its own push records them
    meta = {"pass_id": row.pk, "platform": row.platform}
    devices = WalletDeviceRegistration.objects.filter(wallet_pass_id=row.pk)
    if result is not None:
        devices.filter(pk__in=result.delivered).update(push_pending=False)
        removed, _ = devices.filter(pk__in=result.gone).delete()
        if removed:
            audit.record(None, "wallet_pass.device_unregistered", makerspace=row.makerspace, target=row,
                         meta={**meta, "reason": "push_gone", "count": removed})
    rows = WalletPass.objects.filter(pk=row.pk)
    if not sent:
        attempts = current.push_attempts + 1
        gave_up = attempts >= MAX_PUSH_ATTEMPTS
        if gave_up:
            devices.update(push_pending=False)
        rows.update(push_attempts=attempts, last_push_failed_at=None if gave_up else timezone.now())
        logger.warning("wallet_pass_update_failed", extra={"pass_id": row.pk})
        audit.record(None, "wallet_pass.push_failed", makerspace=row.makerspace, target=row,
                     meta={**meta, "attempts": attempts, "gave_up": gave_up})
        return False
    rows.update(push_attempts=0, last_push_failed_at=None)
    audit.record(None, "wallet_pass.voided" if current.voided_at else "wallet_pass.updated",
                 makerspace=row.makerspace, target=row, meta=meta)
    return True
