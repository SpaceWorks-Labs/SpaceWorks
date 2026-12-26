"""L21b: the two hackathon charges, raised on the team leader and closed only by staff decisions.

`raise_charge` records the debt (charge tracking, `charges.events`) and schedules the optional online
checkout, exactly as a registration charge does. `close_charge` is the one seam for "the thing this
charge paid for will not happen": a pending charge is voided (no money ever moved); a paid one opens a
refund DUE case for the full amount and waits for a staff decision (#59). Money never moves here.
"""

import logging
from dataclasses import replace
from decimal import Decimal

from django.db import IntegrityError, transaction

from apps.audit.services import record
from apps.core.lock_order import lock_makerspace
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES, PAID_PAYMENT_STATUSES

logger = logging.getLogger(__name__)
REPEATABLE_SUBJECTS = ("team_registration", "event_deposit")


def _component(subject_type):
    from apps.payments.pricing.components import Component
    if subject_type == "submission_fee":
        return Component("entry_fee", "Project entry fee", "project", "submission_fee", discountable=False)
    if subject_type == "event_deposit":  # hack-money G10
        return Component("deposit", "Refundable deposit", "registration", "event_deposit", discountable=False)
    return Component("team_fee", "Team registration", "team", "team_registration", discountable=False)


def _snapshot(event, subject_type, amount, currency, target):
    from apps.payments.pricing.quotes import Quote, line
    item = line(_component(subject_type), currency=currency, quantity=1, unit_amount=Decimal(amount),
                rate_source="event_programme_options", target=target, detail={})
    return Quote(domain="events", currency=currency, lines=(replace(item, discount=Decimal("0")),),
                 mode="paid").to_snapshot()


def find_charge(event, subject_type, subject_id, *, locked=False):
    from apps.payments.models import Payment
    rows = Payment.objects.select_for_update() if locked else Payment.objects
    return rows.filter(makerspace=event.makerspace, subject_type=subject_type, subject_id=subject_id).order_by(
        "-programme_generation", "-pk",
    ).first()


@transaction.atomic
@transaction.atomic  # the after-commit callers have no transaction; the tenant lock needs one
def raise_charge(*, event, subject_type, subject_id, member, amount, actor, audit_action, target):
    """Record the current obligation and retain earlier charges for reconciliation."""
    from apps.payments.availability import charge_tracking_enabled, online_payments_enabled
    from apps.payments.models import MakerspacePaymentSettings, Payment
    from apps.payments.services import create_checkout, create_payment
    if not amount or Decimal(amount) <= 0 or not charge_tracking_enabled(event.makerspace, "events"):
        return None
    lock_makerspace(event.makerspace_id, role="write", no_key=True)
    existing = find_charge(event, subject_type, subject_id)
    # B04-F6: a voided entry fee is raised again (a promoted project); a paid or waived one never is.
    repeatable = subject_type in REPEATABLE_SUBJECTS or bool(
        subject_type == "submission_fee" and existing is not None and existing.status == Payment.Status.CANCELED)
    if repeatable:
        type(event).objects.select_for_update().only("pk").get(pk=event.pk)
    existing = find_charge(event, subject_type, subject_id, locked=repeatable)
    generation = 0
    if existing is not None:
        if not repeatable or not _requires_new_charge(existing, actor):
            return existing
        generation = existing.programme_generation + 1
    currency = MakerspacePaymentSettings.for_makerspace(event.makerspace).default_currency
    try:
        with transaction.atomic():
            payment = create_payment(
                makerspace=event.makerspace, subject_type=subject_type, subject_id=subject_id, member=member,
                amount=Decimal(amount), currency=currency, created_by=actor or member, subject_label=event.title,
                due_at=event.starts_at, pricing_snapshot=_snapshot(event, subject_type, amount, currency, target),
                programme_generation=generation)
    except IntegrityError:
        current = find_charge(event, subject_type, subject_id)
        if current is not None and current.programme_generation == generation:
            return current
        raise
    record(actor or member, audit_action, makerspace=event.makerspace, target=payment,
           meta={"event_id": event.pk, "payment_id": payment.pk, "subject_type": subject_type,
                 "previous_payment_id": existing.pk if existing else None})
    if payment.status == Payment.Status.PENDING and online_payments_enabled(event.makerspace, "events"):
        def checkout():
            try:
                create_checkout(payment)
            except Exception:
                logger.error("Programme checkout failed", extra={"payment_id": payment.pk})
        transaction.on_commit(checkout)
    return payment


def _requires_new_charge(payment, actor):
    from django.utils.translation import gettext
    from apps.payments.models import Payment, RefundCase
    from apps.payments.refund_policy import refund_principal, succeeded_total, unrefunded_balance
    from apps.payments.services_refund_cases import void_reversed_due_case
    from .orders_errors import OrderRefused

    if payment.status == Payment.Status.CANCELED:
        return True
    if payment.status not in PAID_PAYMENT_STATUSES:
        return False
    if refund_principal(payment) == 0 or succeeded_total(payment) >= payment.amount:
        return True
    if (unrefunded_balance(payment) < payment.amount or RefundCase.objects.filter(
        payment=payment, separate_capture=False,
        status__in=(RefundCase.Status.APPROVED, RefundCase.Status.APPROVAL_FAILED),
    ).exists()):
        raise OrderRefused("programme_refund_in_progress", gettext("Resolve the previous refund before readmitting."))
    team_charge = payment.subject_type == Payment.SubjectType.TEAM_REGISTRATION
    void_reversed_due_case(payment, actor=actor, reason_code="team_rejected" if team_charge else "registration_cancelled",
                          reason="team_readmitted" if team_charge else "registration_readmitted")
    return False


def settled_or_free(event, subject_type, subject_id):
    """True when no charge is owed or it is paid/waived: the gate a held project or team waits on."""
    payment = find_charge(event, subject_type, subject_id)
    # Payment.Status.CANCELED is spelled "canceled": the old "cancelled" never matched, so a voided
    # charge (staff cancelled the debt) held its project or team forever with nothing left to pay.
    return payment is None or payment.status in (*PAID_OR_WAIVED_PAYMENT_STATUSES, "canceled")


#: Why a programme charge is owed back. A charge is put before staff once, whichever of these came first.
CLOSING_REASONS = {"event_cancelled", "registration_cancelled", "team_rejected", "submission_disqualified",
                   "submission_withdrawn", "not_shortlisted", "deposit_returned"}


def _has_due_case(payment):
    """A standing case owes this charge back. After a voided one, the next is stored as a request with a share."""
    from apps.payments.models import RefundCase
    from apps.payments.refund_case_money import shares_of
    cases = RefundCase.objects.filter(payment=payment, separate_capture=False).exclude(status=RefundCase.Status.VOID)
    return any(case.kind == RefundCase.Kind.DUE or case.reason_code in CLOSING_REASONS
               or any(share.get("reason_code") in CLOSING_REASONS for share in shares_of(case)) for case in cases)


@transaction.atomic
def close_charge(*, event, subject_type, subject_id, actor, reason_code, audit_action, open_due=True,
                 payment_id=None, may_close=None):
    """Void a pending charge, or (``open_due``) open a full-amount refund DUE case on a paid one.
    Never refunds: a staff decision on the case does that."""
    from apps.payments.reconciliation import cancel_pending
    from apps.payments.services_refund_partial import add_due_share
    payment = cancel_pending(makerspace=event.makerspace, subject_type=subject_type, subject_id=subject_id,
                             actor=actor, payment_id=payment_id, may_cancel=may_close)
    if payment is None:
        return None
    case = None
    if payment.status in PAID_PAYMENT_STATUSES and not open_due:
        return None  # Paid and no refund rule: the charge simply stands.
    if payment.status in PAID_PAYMENT_STATUSES and _has_due_case(payment):
        return None  # Already assessed once (a disqualification, a closed team): staff own that case.
    if payment.status in PAID_PAYMENT_STATUSES:
        case = add_due_share(payment, amount=payment.amount, reason_code=reason_code, actor=actor,
                             snapshot={"event_id": event.pk}, take_over=True)
        # No case: nothing is left on the charge now. The entry below still says it was closed, because a refund
        # on its way may yet fail (`refund_reversal._ended_since`).
    record(actor, audit_action, makerspace=event.makerspace, target=payment,
           meta={"event_id": event.pk, "payment_id": payment.pk, "status": payment.status,
                 "refund_case_id": case.pk if case else None})
    return case


CLOSE_ACTIONS = {"submission_fee": "event.submission.fee_closed", "team_registration": "event.team.payment_closed",
                 "event_deposit": "event.deposit.closed"}


def cancelled_event_charges(event):
    """`[(payment_id, subject_type, subject_id)]`: every open or paid charge a cancelled hackathon must close."""
    from apps.events.models import EventRegistration, HackathonSubmission, HackathonTeam
    from apps.payments.models import Payment
    owned = {"submission_fee": HackathonSubmission.objects.filter(event_id=event.pk).values("pk"),
             "team_registration": HackathonTeam.objects.filter(event_id=event.pk).values("pk"),
             # Hack-money G10: a cancelled event returns every deposit (staff still decide the case).
             "event_deposit": EventRegistration.objects.filter(event_id=event.pk).values("pk")}
    rows = []
    for subject_type, subjects in owned.items():
        rows += list(Payment.objects.filter(
            makerspace=event.makerspace, subject_type=subject_type, subject_id__in=subjects,
            status__in=(Payment.Status.PENDING, *PAID_PAYMENT_STATUSES)).values_list("pk", "subject_type", "subject_id"))
    return rows


def close_for_cancelled_event(event, actor):
    """Hack-money G1: a cancelled hackathon closes every entry fee and team charge it raised.

    Called inside the cancelling transaction; the work runs after commit, one charge per
    transaction, because voiding a pending charge may expire a live provider checkout and
    provider I/O never runs under the event lock. Pending charges are voided; a settled one
    opens a full-amount DUE case (`event_cancelled`, decision 60) for staff to decide.
    A charge a cohort signal or a disqualification already closed is left alone.
    """
    rows = cancelled_event_charges(event)
    if not rows:
        return
    event_id = event.pk

    def close_all():
        from apps.events.models import Event
        cancelled = Event.objects.select_related("makerspace").get(pk=event_id)
        for payment_id, subject_type, subject_id in rows:
            try:
                close_charge(event=cancelled, subject_type=subject_type, subject_id=subject_id, actor=actor,
                             payment_id=payment_id,
                             reason_code="event_cancelled", audit_action=CLOSE_ACTIONS[subject_type])
            except Exception:  # one provider outage never strands the others; the refund sweep recovers it
                logger.exception("Programme charge close failed", extra={"subject_id": subject_id})

    transaction.on_commit(close_all)
