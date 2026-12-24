"""One receipt mail, sent now, and what really happened to it (decision 2224).

A receipt somebody asked for at the counter is sent directly, not through the notification
matrix, so "sent" means it was handed over for sending. The person's own opt-out and the
suppression list still apply. The address goes on no envelope and into no audit entry.
"""

import logging


from apps.integrations.dispatch_outbox import DAILY_QUOTA_REASON, DISABLED_EMAIL_REASONS
from apps.integrations.transient_mail import accepted
from config.locale_resolution import override_for

logger = logging.getLogger(__name__)
EVENT = "shop_order_receipt"


def send_receipt(order, address):
    """``{"sent": bool, "reason": str}``; reason is one of email_off, address_blocked,
    limit_reached, opted_out, failed, or empty when sent."""
    from apps.integrations.dispatch import dispatch_email
    from apps.makerspaces.website_directory import public_url
    from apps.operations.notifications_p2 import _record_failed_mail

    from .notices import _copy, status_token

    space, buyer = order.makerspace, order.buyer if order.buyer_id else None
    lowered = address.casefold()
    own = bool(buyer) and lowered == (buyer.email or "").casefold()
    with override_for(user=buyer, makerspace=space):
        subject, text = (str(part) for part in _copy(order, EVENT))
    # The signed status link shows the pickup code: only for a guest, and only to the order's own address.
    if buyer is None and lowered == (order.guest_email or "").casefold():
        text = f"{text}\n\n{public_url(space, 'shop/order', status_token(order))}"
    values = dict(makerspace=space, to_email=address, subject=subject, text_body=text, stream="payments",
                  event=EVENT, audience="requester", feature="payments", persist_body=False, sync=True,
                  recipient_id=buyer.pk if own else None, source_kind="", source_id=None,
                  source_metadata={"p2_direct": f"shop-receipt:{order.pk}"})
    try:
        log = dispatch_email(**values)
        if log is not None:
            log.refresh_from_db(fields=["status", "error", "source_metadata"])
    except Exception as exc:
        logger.exception("shop_receipt_mail_failed", extra={"makerspace_id": space.pk, "order_id": order.pk})
        _record_failed_mail(values, exc)
        return {"sent": False, "reason": "failed"}
    return _outcome(log)


def _outcome(log):
    if log is None:
        return {"sent": False, "reason": "failed"}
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


def receipt_for_sale(order, address, actor):
    """The till's address field. The sale is already committed, so nothing here can undo it;
    a replayed sale reports the first attempt instead of mailing again."""
    from apps.audit.models import AuditLog

    from .receipts import email_receipt

    try:
        first = AuditLog.objects.filter(makerspace_id=order.makerspace_id, action="shop.receipt_emailed",
                                        target_id=str(order.pk)).order_by("pk").first()
        if first is not None and "sent" in first.meta:
            return {"sent": first.meta["sent"], "reason": first.meta.get("reason", "")}
        return email_receipt(order, address, actor=actor)
    except Exception:
        logger.exception("shop_sale_receipt_failed", extra={"order_id": order.pk})
        return {"sent": False, "reason": "failed"}
