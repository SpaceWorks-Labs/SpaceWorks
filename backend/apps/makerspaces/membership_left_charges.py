"""A membership charge whose membership or term is over (backend-B05-r13 F1 and F2).

Leaving never waits for a payment staff are checking (decision 2367), so its charge outlives the
membership. Once decided, one of two things happens: nothing is coming and the charge is cancelled
(`membership_claim_reminders`), or the money arrives and is owed back (`open_case_for_late_money`).
"""
from django.db.models import Exists, F, OuterRef, Q

from apps.makerspaces.models import MakerspaceMembership, MembershipRequest, MembershipTerm
from apps.payments.constants import PAID_PAYMENT_STATUSES
from apps.payments.models import Payment, RefundCase
from apps.payments.refund_case_money import has_due_case

Subject = Payment.SubjectType
CANCELLED = MembershipTerm.Status.CANCELLED


def over():
    """The one definition of "over". Dues of somebody who came back belong to the membership they
    have now (`membership_payments._get_or_create` keeps that charge), so they are never over."""
    left = MakerspaceMembership.objects.filter(status="revoked")
    terms = MembershipTerm.objects.all()
    # A renewal pays for the NEXT term. One that was opened decides; else nothing will open it.
    renewals = terms.filter(Q(next_term__status=CANCELLED) | Q(next_term__isnull=True) & (
        Q(status=CANCELLED) | Q(membership__status="revoked")))
    # Came back since: the admission's own term was cancelled when they left.
    admissions = MembershipRequest.objects.filter(admission_managed=True, state="active").filter(
        Exists(left.filter(makerspace_id=OuterRef("makerspace_id"), user_id=OuterRef("user_id")))
        | Exists(terms.filter(admission_request_id=OuterRef("pk"), status=CANCELLED,
                              membership__activated_at__gt=F("created_at"))))
    return (Q(subject_type=Subject.MAKERSPACE_MEMBERSHIP, subject_id__in=left.values("pk"))
            | Q(subject_type=Subject.MEMBERSHIP_TERM, subject_id__in=renewals.values("pk"))
            | Q(subject_type=Subject.MEMBERSHIP_TERM_START,
                subject_id__in=terms.filter(status=CANCELLED).values("pk"))
            | Q(subject_type=Subject.MEMBERSHIP_REQUEST, subject_id__in=admissions.values("pk")))


def dead_unpaid():
    """Unpaid charges that are being ended: what they paid for is over, or their application is closed."""
    closed = MembershipRequest.objects.filter(admission_managed=True, state__in=("expired", "canceled", "revoked"))
    return over() | Q(subject_type=Subject.MEMBERSHIP_REQUEST, subject_id__in=closed.values("pk"))


def owed_no_more(member_ids):
    """Ids of these people's unpaid charges that nobody can pay any more and no money is coming for.

    A former member's new application counts too while it cannot be paid (`without_closed_charges` hides it)."""
    from apps.makerspaces.membership_charge_holds import MEMBERSHIP_SUBJECTS, money_under_way
    from apps.payments.admission_access import admission_payment_queryset

    former = MakerspaceMembership.objects.filter(
        user_id=OuterRef("member_id"), makerspace_id=OuterRef("makerspace_id")).exclude(status="active")
    rows = Payment.objects.filter(
        dead_unpaid() | Q(Exists(former), subject_type=Subject.MEMBERSHIP_REQUEST),
        member_id__in=member_ids, status=Payment.Status.PENDING, subject_type__in=MEMBERSHIP_SUBJECTS)
    return [payment.pk for payment in rows if not money_under_way(payment) and not (
        payment.subject_type == Subject.MEMBERSHIP_REQUEST
        and admission_payment_queryset(payment.member, payment.makerspace_id).filter(pk=payment.pk).exists())]


def _entries(payment, target_type, target_id, *actions):
    from apps.audit.models import AuditLog
    from apps.operations.notifications_p2 import scoped

    return scoped(AuditLog, payment.makerspace_id).filter(
        action__in=actions, target_type=target_type, target_id=str(target_id)).order_by("pk")


def ended_at(payment):
    """When what this charge paid for ended. The caller knows that it is over."""
    from apps.payments.refund_policy_membership import term_for_payment

    term = term_for_payment(payment)
    if term is None and payment.subject_type == Subject.MEMBERSHIP_TERM:  # the next term never opened
        term = MembershipTerm.objects.filter(pk=payment.subject_id).first()
    if term is not None and term.status == CANCELLED:
        at = _entries(payment, "makerspaces.membershipterm", term.pk, "membership.term_cancelled").values_list(
            "created_at", flat=True).first()
        if at is not None:
            return at
    return MakerspaceMembership.objects.filter(
        makerspace_id=payment.makerspace_id, user_id=payment.member_id, status="revoked",
    ).values_list("revoked_at", flat=True).first()


def settled_at(payment):
    """When the money was first recorded. A waived charge can still be paid on an open checkout page, which
    writes an action of its own; for any other charge that action is a second capture, not this money."""
    from apps.audit.constants import PAYMENT_PAID_OFFLINE_ACTION

    after_terminal = "payment.paid_after_terminal"
    rows = _entries(payment, "payments.payment", payment.pk, "payment.paid_online", PAYMENT_PAID_OFFLINE_ACTION,
                    after_terminal).values_list("action", "meta", "created_at")
    return next((at for action, meta, at in rows
                 if action != after_terminal or (meta or {}).get("prior_status") == Payment.Status.WAIVED), None)


def late_end(payment):
    """The end, when the money was recorded only after it; else None. What was paid before leaving is
    settled by the leaving itself (`cancel_or_hold`), and dues paid by then stay a member's request."""
    ended, settled = ended_at(payment), settled_at(payment)
    return ended if ended and settled and settled >= ended else None


def open_case_for_late_money(payment_id):
    """One refund case for money recorded after the end; None when there is nothing to open.

    The settlement and the refund sweep both come here. The payment lock decides between them: whoever
    is second finds the case. A term follows the space's refund policy. Dues, an admission and a space
    without a policy have no rule for this, so the whole amount is put before staff, who decide."""
    from apps.core.lock_order import lock_makerspaces
    from apps.payments.refund_policy_membership import membership_policy, term_for_payment
    from apps.payments.services_refund_cases import open_due_case
    from apps.payments.services_refund_partial import add_due_share
    from apps.tenant_migration.gate_runtime import tenant_write

    seed = Payment.objects.filter(pk=payment_id).first()
    if seed is None:
        return None
    with tenant_write(seed.makerspace_id):
        lock_makerspaces((seed.makerspace_id,), role="write", serialize=True)
        list(MakerspaceMembership.objects.select_for_update().filter(  # leaving holds this row
            makerspace_id=seed.makerspace_id, user_id=seed.member_id).order_by("pk"))
        payment = Payment.objects.select_for_update().get(pk=seed.pk, makerspace_id=seed.makerspace_id)
        if payment.status not in PAID_PAYMENT_STATUSES or not Payment.objects.filter(over(), pk=payment.pk).exists():
            return None
        cases = payment.refund_cases
        if cases.filter(Q(kind=RefundCase.Kind.DUE, separate_capture=False)
                        | Q(policy_snapshot__shares__contains=[{"late_money": True}])).exists():
            return None
        end = late_end(payment)
        if end is None:
            return None
        reason = RefundCase.ReasonCode.MEMBERSHIP_CANCELLED
        if (payment.subject_type in (Subject.MEMBERSHIP_TERM, Subject.MEMBERSHIP_TERM_START)
                and membership_policy(payment, term_for_payment(payment)) is not None):
            return open_due_case(payment, reason_code=reason, actor=None, cancelled_at=end)
        return add_due_share(payment, amount=payment.amount, reason_code=reason, actor=None, take_over=True,
                             snapshot={"late_money": True, "ended_at": end.isoformat()})


def late_money(space, *, since):
    """Paid charges of things that are over, without a case. `updated_at` moves when money is recorded,
    so a claim confirmed long after the leaving is found too."""
    return Payment.objects.filter(
        over(), makerspace=space, status__in=PAID_PAYMENT_STATUSES, updated_at__gte=since,
    ).exclude(has_due_case()).order_by("pk")
