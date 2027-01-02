"""Delivery lease token: a stale worker must not write after another worker took the row over.

``updated_at`` is not a usable fence (several seams save locked copies and desync it), so a
claim or takeover writes a fresh ``lease_token`` in the same locked transaction that moves the
row to SENDING. Every later worker write is a conditional UPDATE on ``(pk, lease_token)``;
zero rows means the lease was lost and the worker stops without side effects. No lock is held
across the provider call.
"""
import uuid
from functools import wraps

from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspace_rows, lock_makerspaces


class LeaseLost(Exception):
    """The row was claimed by another worker after this one took its lease."""


def new_token() -> str:
    return uuid.uuid4().hex


def lease_save(log, update_fields) -> None:
    """Persist ``update_fields`` only while this worker still holds the lease."""
    fields = [f for f in update_fields if f != "updated_at"]
    values = {f: getattr(log, f) for f in fields}
    now = timezone.now()
    with transaction.atomic():
        from .broadcasts_registry import ADAPTERS

        if (getattr(log, "source_kind", "") in ADAPTERS and values.get("status") == "skipped"
                and values.get("error") == "delivery_source_no_longer_eligible"):
            # A terminal refusal may retire a queued broadcast after archival.
            lock_makerspace_rows((log.makerspace_id,), role="write", no_key=True,
                                 pii_tenants=(), archived_cleanup=(log.makerspace_id,)).get()
        else:
            lock_makerspaces((log.makerspace_id,), role="write", pii_tenants=())
        updated = type(log).objects.filter(pk=log.pk, makerspace_id=log.makerspace_id,
                                           lease_token=log.lease_token).update(updated_at=now, **values)
        if not updated:
            raise LeaseLost(log.pk)
    log.updated_at = now
    _fire_save_side_effects(log)


def _fire_save_side_effects(log) -> None:
    """A queryset ``.update()`` skips ``post_save``; replay the one EmailLog receiver for the lease winner.

    Only reached after the conditional UPDATE matched, so a worker that lost the lease never
    notifies. The receiver gates on ``attempts == 1 and status == failed`` and the fan-out
    identity is keyed on the log, so repeated saves of the same failure stay exactly-once.
    """
    from .models import EmailLog
    if isinstance(log, EmailLog):
        from apps.operations.notifications_p2_alerts import on_email_saved
        on_email_saved(EmailLog, log)


def refresh_keeping_lease(log) -> None:
    """Reload ``log`` without adopting the stored token: a stale holder must stay fenced out."""
    token = log.lease_token
    log.refresh_from_db()
    log.lease_token = token


def assert_lease(log) -> None:
    """Holder check immediately before the outbound call."""
    if not type(log).objects.filter(pk=log.pk, lease_token=log.lease_token).exists():
        raise LeaseLost(log.pk)


def lease_guarded(fn):
    """A worker that lost its lease returns the row untouched: no send, no audit."""
    @wraps(fn)
    def wrapper(log, *args, **kwargs):
        try:
            return fn(log, *args, **kwargs)
        except LeaseLost:
            return log
    return wrapper
