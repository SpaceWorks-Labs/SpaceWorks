"""A price promised while the plan was open (decision 2298).

Closing a plan stops new requests, not charges already raised: the applicant may pay and join
until the charge's due date, or for 14 days when it has none. A closed space keeps its own rule.
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES

PROMISE_WITHOUT_DUE_DATE = timedelta(days=14)


def promise_holds(row, payment=None, *, now=None):
    """Whether `row`'s admission charge still buys the membership although its plan closed."""
    payment = payment or (row.admission_payment if row.admission_payment_id else None)
    if payment is None:
        return False
    at = now or timezone.now()
    if payment.status in PAID_OR_WAIVED_PAYMENT_STATUSES:
        at = min(at, payment.updated_at)  # paid in time, even when activation runs later
    return at <= (payment.due_at or payment.created_at + PROMISE_WITHOUT_DUE_DATE)


def lapsed_admissions(makerspace_id):
    """Applications whose plan closed and whose time to pay has passed. Reopening the plan restores them."""
    from apps.makerspaces.models import MembershipRequest

    now = timezone.now()
    return MembershipRequest.objects.filter(
        Q(admission_payment__due_at__lt=now)
        | Q(admission_payment__due_at__isnull=True, admission_payment__created_at__lt=now - PROMISE_WITHOUT_DUE_DATE),
        makerspace_id=makerspace_id, state="awaiting_payment", selected_plan__join_mode="closed",
    )


def unpaid_admissions(plan):
    """Approved applications on a closed `plan` that were charged and have not paid yet."""
    from apps.makerspaces.models import MembershipRequest

    if plan.join_mode != "closed":
        return MembershipRequest.objects.none()
    return MembershipRequest.objects.filter(
        makerspace_id=plan.makerspace_id, selected_plan=plan, state="awaiting_payment",
        admission_payment__status="pending",
    )


def cancel_unpaid_admissions(actor, plan):
    """Staff's choice after closing a plan. Caller holds the space lock and has checked authority.

    Closing the application cancels its charge, which also closes an open checkout page.
    """
    from apps.makerspaces.membership_admission_notifications import notify_admission
    from apps.makerspaces.membership_admission_payments import close_admission

    for row in unpaid_admissions(plan).select_for_update(of=("self",)).order_by("pk"):
        close_admission(actor, row)
        notify_admission(row, "plan_closed")
