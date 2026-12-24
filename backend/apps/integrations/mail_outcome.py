"""Send one private mail now and say what really happened to it (decision 2224)."""

import logging

from .dispatch_outbox import DAILY_QUOTA_REASON, DISABLED_EMAIL_REASONS
from .transient_mail import accepted

logger = logging.getLogger(__name__)
FAILED = {"sent": False, "reason": "failed"}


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
