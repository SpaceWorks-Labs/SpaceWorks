"""A pay link for a guest staff just added (release 2 L6, G33).

"Add guest" registers a real account; when the ticket has a price, its charge is raised
on that account. This hands staff the link the guest pays through -- the live hosted
checkout when the space takes online payments, else the guest's own payments page -- and
can email it to the guest's account address. An account charge never gets an L5
bearer pay link (those are for account-less charges only): the guest signs in to pay.
"""

from uuid import uuid4

from django.utils.translation import gettext
from apps.core.lock_order import makerspace_write_boundary
from apps.audit.services import record


def member_payments_url(makerspace):
    from apps.integrations.notification_links import local_link
    return local_link(makerspace, "member", "payments")


def pay_link(registration, *, actor, send=False):
    """``(url, delivery)``: the link, and what really happened to the mail when one was asked for."""
    from apps.payments.availability import online_payments_enabled
    from .orders_errors import OrderRefused
    from .services_checkin import pending_ticket_charge
    payment = pending_ticket_charge(registration)
    if payment is None or registration.member_id is None:
        raise OrderRefused("nothing_to_collect", gettext("This ticket has nothing left to pay."))
    url = ""
    if online_payments_enabled(payment.makerspace, "events"):
        from apps.payments.services import create_checkout_url
        try:
            url = create_checkout_url(payment.pk, actor=actor) or ""
        except Exception:
            url = ""
    url = url or member_payments_url(payment.makerspace)
    event = registration.event
    with makerspace_write_boundary((event.makerspace_id,), role="write", pii_tenants=()):
        record(actor, "event.pay_link_issued", makerspace=event.makerspace, target=registration,
               meta={"registration_id": registration.pk, "payment_id": payment.pk, "emailed": bool(send)})
    # Sent after the commit, so the answer is what happened and not what was asked.
    delivery = _mail_link(registration, payment, url) if send else {"sent": False, "reason": ""}
    return url, delivery


def _mail_link(registration, payment, url):
    from apps.integrations.mail_outcome import send_now, send_once

    event, member = registration.event, registration.member
    space = event.makerspace
    if not member.email:
        return {"sent": False, "reason": "no_address"}
    text = (f"{space.name} added you to {event.title}. Your ticket costs "
            f"{payment.currency.upper()} {payment.amount}.\nSign in and pay here: {url}\n")
    values = dict(
        makerspace=space, to_email=member.email, subject=gettext('Payment for {title}').format(title=event.title),
        text_body=text, stream="events", event="ticket_pay_link", audience="requester", feature="",
        persist_body=False, sync=True, recipient_id=member.pk, source_kind="", source_id=None,
        source_metadata={"p2_direct": f"ticket-pay-link:{payment.pk}:{uuid4().hex[:12]}"})
    return send_once(f"ticket-pay-link:{payment.pk}", member.email, lambda: send_now(values))
