"""One receipt mail, sent now, and what really happened to it (decision 2224).

A receipt somebody asked for at the counter is sent directly, not through the notification
matrix, so "sent" means it was handed over for sending. The person's own opt-out and the
suppression list still apply. The address goes on no envelope and into no audit entry.
"""

import logging
from uuid import uuid4

from apps.integrations.mail_outcome import send_now
from config.locale_resolution import override_for

logger = logging.getLogger(__name__)
EVENT = "shop_order_receipt"


def send_receipt(order, address):
    """``{"sent": bool, "reason": str}``, with the reasons of `integrations.mail_outcome`."""
    from apps.makerspaces.website_directory import public_url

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
                  # One key per send: a resend that fails must not rewrite the mail still waiting.
                  source_metadata={"p2_direct": f"shop-receipt:{order.pk}:{uuid4().hex[:12]}"})
    return send_now(values)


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
        return email_receipt(order, address, actor=actor, confirm_other=True)  # typing it at the till confirms it
    except Exception:
        logger.exception("shop_sale_receipt_failed", extra={"order_id": order.pk})
        return {"sent": False, "reason": "failed"}
