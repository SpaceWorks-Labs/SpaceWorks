"""Send one private mail now and say what really happened to it (decision 2224)."""

import hashlib
import logging

from django.core.cache import cache
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .dispatch_outbox import DAILY_QUOTA_REASON, DISABLED_EMAIL_REASONS
from .transient_mail import accepted

logger = logging.getLogger(__name__)
FAILED = {"sent": False, "reason": "failed"}
PAUSE_SECONDS = 120


def send_once(subject: str, address: str, send) -> dict:
    """``send()`` unless the same mail just went to the same address, then ``already_sent`` with ``sent_at``.

    The pause is claimed before sending with the cache's atomic add, so requests arriving together cannot
    all get through. A mail that was not handed over, or a ``send`` that raised, gives the claim back."""
    digest = hashlib.sha256(f"{subject}:{address.strip().casefold()}".encode()).hexdigest()
    key, now = f"mail-pause:{digest}", timezone.now()
    if not cache.add(key, now.isoformat(), PAUSE_SECONDS):
        return {"sent": False, "reason": "already_sent", "sent_at": parse_datetime(cache.get(key) or "") or now}
    try:
        result = send()
    except Exception:
        logger.exception("private_mail_not_built")
        result = dict(FAILED)  # nothing went: say so, and let the next press try again
    if not result["sent"]:
        cache.delete(key)
    return result


def send_now(values) -> dict:
    """``{"sent": bool, "reason": str}``; reason is one of email_off, address_blocked,
    limit_reached, opted_out, failed, or empty when sent. ``values`` are `dispatch_email`'s."""
    from apps.operations.notifications_p2 import _record_failed_mail

    from .dispatch import dispatch_email

    try:
        log = dispatch_email(**values)
        if log is not None:
            log.refresh_from_db(fields=["status", "error", "source_metadata"])
    except Exception as exc:
        logger.exception("private_mail_failed", extra={"makerspace_id": values["makerspace"].pk,
                                                       "event": values["event"]})
        _record_failed_mail(values, exc)
        return dict(FAILED)
    return outcome(log)


def outcome(log) -> dict:
    if log is None:
        return dict(FAILED)
    if accepted(log):
        return {"sent": True, "reason": ""}
    if (log.source_metadata or {}).get("quota_refusal") or log.error == DAILY_QUOTA_REASON:
        reason = "limit_reached"
    elif log.error == "email_address_suppressed":
        reason = "address_blocked"
    elif log.error == "email_member_opted_out":
        reason = "opted_out"
    elif log.error in DISABLED_EMAIL_REASONS or log.error == "platform_email_disabled":
        reason = "email_off"
    else:
        reason = "failed"
    return {"sent": False, "reason": reason}
