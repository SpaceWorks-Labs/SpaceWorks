"""Publish a pass's new content, then tell the wallets.

The new content tag is committed BEFORE any push, so a device that asks the moment it is
woken gets the new pass. Delivery is recorded separately: each Apple device on its own,
retried by the sweep at most `MAX_PUSH_ATTEMPTS` times. A void is never abandoned: while the
provider has not confirmed it (or said the pass is gone) it is retried every `RETRY_VOID_EVERY`
after those attempts. A newer publish supersedes the results of an older push.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace_rows

from ..models import WalletDeviceRegistration, WalletPass
from .content import closed_space_q, content_digest, holder_departed, space_closed

logger = logging.getLogger(__name__)
MAX_PUSH_ATTEMPTS = 5
RETRY_VOID_EVERY = timedelta(days=1)


def backed_off_voids(now):
    """Voided passes past the quick attempts, tried less than a day ago."""
    return Q(voided_at__isnull=False, push_attempts__gte=MAX_PUSH_ATTEMPTS,
             last_push_failed_at__gt=now - RETRY_VOID_EVERY)


def backed_off_closed(now):
    """The same wait for the passes of a closed space, which are void as well."""
    return closed_space_q() & Q(push_attempts__gte=MAX_PUSH_ATTEMPTS, last_push_failed_at__gt=now - RETRY_VOID_EVERY)


def _lock_space(row):
    """The pass's space. A closed one is admitted too: its passes can only be told that they are void."""
    return lock_makerspace_rows((row.makerspace_id,), role="write", archived_cleanup=(row.makerspace_id,)).get()


def open_revocations(makerspace):
    """Revoked passes a provider has not confirmed after at least one try (shown to staff)."""
    return WalletPass.objects.filter(makerspace=makerspace, voided_at__isnull=False,
                                     last_push_failed_at__isnull=False, push_attempts__gte=1).count()


@transaction.atomic
def publish(row, content):
    """Make ``content`` the served version -> the new generation."""
    _lock_space(row)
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
        # The state as of this send, not as of when the content was built.
        row.voided_at = WalletPass.objects.values_list("voided_at", flat=True).get(pk=row.pk)
        if holder_departed(row.holder_kind, getattr(row, row.holder_kind)):
            content = {**content, "name": ""}
        if row.platform == "apple":
            from .apple_push import PushResult, notify
            answer = notify(row)
            result = answer if isinstance(answer, PushResult) else None
            sent = result is None or not result.failed
        else:
            from .google import push_update
            sent = bool(push_update(row, content))
    except Exception:
        logger.warning("wallet_pass_update_failed", extra={"pass_id": row.pk})
    return _record(row, generation, result, sent)


@transaction.atomic
def _record(row, generation, result, sent):
    closed = space_closed(_lock_space(row))
    current = WalletPass.objects.select_for_update().get(pk=row.pk)
    if current.generation != generation:
        return sent  # a newer publish marked every device again; its own push records them
    devices = WalletDeviceRegistration.objects.filter(wallet_pass_id=row.pk)
    if result is not None:
        devices.filter(pk__in=result.delivered).update(push_pending=False)
        removed, _ = devices.filter(pk__in=result.gone).delete()
        if removed:
            audit.record(None, "wallet_pass.device_unregistered", makerspace=row.makerspace, target=row,
                         meta={"pass_id": row.pk, "platform": row.platform,
                               "reason": "push_gone", "count": removed})
    rows = WalletPass.objects.filter(pk=row.pk)
    if not sent:
        attempts = min(current.push_attempts + 1, MAX_PUSH_ATTEMPTS + 1)
        # Only a single dead Apple device (another device of the pass was reached, so the provider
        # works) is given up on for a voided pass; a void nobody received is retried for good.
        reached = result is not None and devices.filter(push_pending=False).exists()
        void_open = (bool(current.voided_at) or closed) and not reached
        gave_up = attempts >= MAX_PUSH_ATTEMPTS and not void_open
        if gave_up:
            devices.update(push_pending=False)
        rows.update(push_attempts=attempts, last_push_failed_at=None if gave_up else timezone.now())
        logger.warning("wallet_pass_update_failed", extra={"pass_id": row.pk})
        audit.record(None, "wallet_pass.push_failed", makerspace=row.makerspace, target=row,
                     meta={"pass_id": row.pk, "platform": row.platform, "attempts": attempts,
                           "gave_up": gave_up, "void_open": void_open})
        return False
    rows.update(push_attempts=0, last_push_failed_at=None)
    if current.voided_at or closed:  # two literal writers, so the audit catalogue can read what each one records
        audit.record(None, "wallet_pass.voided", makerspace=row.makerspace, target=row,
                     meta={"pass_id": row.pk, "platform": row.platform})
    else:
        audit.record(None, "wallet_pass.updated", makerspace=row.makerspace, target=row,
                     meta={"pass_id": row.pk, "platform": row.platform})
    return True
