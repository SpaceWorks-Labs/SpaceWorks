"""Lane L5 notices: staff hear about claims, held captures and disputes; the payer hears
the claim decision. Rendered through the generic `payments` templates, so no amount,
reference or note reaches a staff chat room -- staff read those in the console.
"""

from django.utils import timezone
from django.utils.translation import gettext, ngettext

from apps.integrations.email_templates_registry_helpers import bag
from apps.integrations.notification_links import payment_link
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.operations.notifications_p2 import fanout, revision, safe_notification, scoped, staff_link, template

SOURCE = "payments.l5"
STAFF_EVENTS = frozenset({"paid_claim_received", "settlement_awaiting_confirmation", "capture_flagged",
                          "dispute_opened", "checkout_unverifiable", "refund_needs_check"})
MEMBER_EVENTS = frozenset({"paid_claim_confirmed", "paid_claim_rejected"})


def _payment(envelope):
    from .models import Payment
    return scoped(Payment, envelope.makerspace_id).select_related("makerspace", "member").filter(
        pk=envelope.context.get("payment_id")).first()


def _rendered(payment, event, audience, *, duplicate=False):
    space = payment.makerspace
    subject = {"id": payment.pk, "status": str(payment.status)[:160]}
    if event == "checkout_unverifiable":
        subject["status"] = _unverifiable_count(space)
    if event == "refund_needs_check" and duplicate:
        subject["status"] = gettext("a refund was paid twice, please check with the payment provider")
    elif event == "refund_needs_check":
        subject["status"] = (
            gettext("a refund is still not confirmed, please check with the payment provider") if _refund_is_late(payment)
            else gettext("something was cancelled, but no refund was offered"))
    if audience != "staff":
        subject.update(amount=str(payment.amount)[:32], currency=str(payment.currency)[:8], due_date="")
    return template(space, "payments", audience, event,
        {"makerspace": bag(name=space.name), "event_name": event, "subject": bag(**subject)},
        link=payment_link(space) if audience != "staff" else staff_link(space, "payments"))


def _refund_is_late(payment):
    from .gateway_poll import REFUND_POLL_FOR
    from .models import Refund

    return Refund.objects.filter(payment=payment, status=Refund.Status.PENDING,
                                 created_at__lt=timezone.now() - REFUND_POLL_FOR).exists()


def _unverifiable_count(space):
    """One notice stands for every such page of the space (the count the sweep recorded)."""
    from apps.audit.models import AuditLog

    row = AuditLog.objects.filter(makerspace_id=space.pk, action="payment.checkout_unverifiable"
                                  ).order_by("-created_at", "-pk").first()
    count = (row.meta or {}).get("count", 1) if row is not None else 1
    return ngettext("%(count)d payment page cannot be checked",
                    "%(count)d payment pages cannot be checked", count) % {"count": count}


def eligible(envelope):
    payment = _payment(envelope)
    if payment is None or envelope.event not in STAFF_EVENTS | MEMBER_EVENTS:
        return False
    if envelope.event == "settlement_awaiting_confirmation":
        # Decision 623: the maker never hears about their own proposal; only the confirmers do.
        proposer = payment.settlement_confirmations.filter(pk=envelope.source_id).values_list(
            "proposed_by_id", flat=True).first()
        return envelope.audience == "staff" and proposer is not None and envelope.recipient_id != proposer
    if envelope.event in STAFF_EVENTS:
        return envelope.audience == "staff"
    return envelope.audience != "staff" and payment.member_id == envelope.recipient_id


def render(envelope):
    return _rendered(_payment(envelope), envelope.event, envelope.audience,
                     duplicate=bool(envelope.context.get("duplicate")))


def _notify(payment, row, event, marker, *, exclude_staff_ids=()):
    member_event = event in MEMBER_EVENTS
    space = payment.makerspace
    duplicate = str(marker).startswith("duplicate:")  # one refund that was also sent again
    return fanout(row=row, space=space, feature="payments", stream="payments", event=event, source_kind=SOURCE,
        revision=revision(type(row).__name__, row.pk, event, marker),
        owner=payment.member if member_event else None,
        owner_body=_rendered(payment, event, "requester") if member_event else None,
        staff_body=_rendered(payment, event, "staff", duplicate=duplicate), staff=not member_event, exclude_staff_ids=exclude_staff_ids,
        context={"payment_id": payment.pk, "row_kind": type(row).__name__, **({"duplicate": True} if duplicate else {})},
        owner_context={"makerspace": bag(name=space.name), "event_name": event},
        staff_context={"makerspace": bag(name=space.name), "event_name": event})


@safe_notification
def notify_claim(claim, event):
    return _notify(claim.payment, claim, event, claim.decided_at or claim.created_at)


@safe_notification
def remind_claim(claim, week):
    """The same notice again for a claim still undecided, once per week."""
    return _notify(claim.payment, claim, "paid_claim_received", f"week:{week}")


@safe_notification
def remind_confirmation(confirmation, week):
    return _notify(confirmation.payment, confirmation, "settlement_awaiting_confirmation", f"week:{week}",
                   exclude_staff_ids=(confirmation.proposed_by_id,))


@safe_notification
def notify_confirmation(confirmation):
    return _notify(confirmation.payment, confirmation, "settlement_awaiting_confirmation", confirmation.created_at,
                   exclude_staff_ids=(confirmation.proposed_by_id,))


@safe_notification
def notify_capture_flag(flag):
    return _notify(flag.payment, flag, "capture_flagged", flag.flagged_at)


@safe_notification
def notify_dispute(dispute, *, reopened_at=None):
    return _notify(dispute.payment, dispute, "dispute_opened", reopened_at or dispute.opened_at)


@safe_notification
def notify_checkout_unverifiable(payment, report_id):
    return _notify(payment, payment, "checkout_unverifiable", report_id)


@safe_notification
def notify_refund_needs_check(payment, report_id):
    return _notify(payment, payment, "refund_needs_check", report_id)


def register():
    register_source(SOURCE, NotificationSource(eligible, render))
