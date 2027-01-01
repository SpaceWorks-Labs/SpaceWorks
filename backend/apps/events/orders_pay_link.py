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
from apps.accounts.staff_identity import actor_ids_for
from config.locale_resolution import override_for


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
    # Sent first, so the answer and the audit entry say what happened and not what was asked.
    delivery = _mail_link(registration, payment, url) if send else {"sent": False, "reason": ""}
    with makerspace_write_boundary((event.makerspace_id,), role="write", pii_tenants=()):
        record(actor, "event.pay_link_issued", makerspace=event.makerspace, target=registration,
               meta={"registration_id": registration.pk, "payment_id": payment.pk, "emailed": delivery["sent"]})
    return url, delivery


def _added_by(registration):
    """Who created the registration, as the audit trail has it; None when nobody signed in did."""
    from apps.audit.models import AuditLog

    return (AuditLog.objects.filter(makerspace_id=registration.event.makerspace_id, action="event.registration_created",
                                    meta__registration_id=registration.pk)
            .order_by("pk").values_list("actor_id", flat=True).first())


def _words(registration, payment, url):
    """Subject and body in the reader's language, saying only what really happened."""
    event, member = registration.event, registration.member
    creator = _added_by(registration)
    own_accounts = actor_ids_for(member)  # the audit entry keeps the account used before a link
    values = {"space": event.makerspace.name, "title": event.title,
              "amount": f"{payment.currency.upper()} {payment.amount}", "url": url}
    with override_for(user=member, makerspace=event.makerspace):
        if creator in own_accounts:
            first = gettext("You signed up for %(title)s (%(space)s). Your ticket is not paid yet: %(amount)s.")
        elif creator:
            first = gettext("%(space)s added you to %(title)s. Your ticket costs %(amount)s.")
        else:
            first = gettext("Your place at %(title)s (%(space)s) is not paid yet. Amount due: %(amount)s.")
        pay_here = gettext("Sign in and pay here: %(url)s")  # not inside the f-string: some gettext versions miss it there
        text = f"{first % values}\n{pay_here % values}\n"
        return gettext('Payment for {title}').format(title=event.title), text


def _mail_link(registration, payment, url):
    from apps.integrations.mail_outcome import send_now, send_once

    space, member = registration.event.makerspace, registration.member
    if not member.email:
        return {"sent": False, "reason": "no_address"}
    subject, text = _words(registration, payment, url)
    values = dict(
        makerspace=space, to_email=member.email, subject=subject, text_body=text, stream="events",
        event="ticket_pay_link", audience="requester", feature="", persist_body=False, sync=True,
        recipient_id=member.pk, source_kind="", source_id=None,
        source_metadata={"p2_direct": f"ticket-pay-link:{payment.pk}:{uuid4().hex[:12]}"})
    return send_once(f"ticket-pay-link:{payment.pk}", member.email, lambda: send_now(values))
