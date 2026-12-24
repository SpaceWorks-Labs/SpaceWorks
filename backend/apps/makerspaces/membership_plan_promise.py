"""A price promised while the plan was open (decision 2298).

Closing a plan stops new requests, not charges already raised: the applicant may pay and join
until the later of 14 days after the charge was raised and the end of its due day on the space's
clock (decision 2314). A closed space keeps its own rule.
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES

PROMISE = timedelta(days=14)


def deadline(payment):
    """The instant the promise ends. A due date may only make it later: on default billing
    settings a charge is due the moment it is raised."""
    end = payment.created_at + PROMISE
    if payment.due_at is None:
        return end
    due_day = to_local(payment.makerspace, payment.due_at).date()
    return max(end, local_day_bounds(payment.makerspace, due_day)[1])


def promise_holds(row, payment=None, *, now=None):
    """Whether `row`'s admission charge still buys the membership although its plan closed."""
    payment = payment or (row.admission_payment if row.admission_payment_id else None)
    if payment is None:
        return False
    at = now or timezone.now()
    if payment.status in PAID_OR_WAIVED_PAYMENT_STATUSES:
        at = min(at, payment.updated_at)  # paid in time, even when activation runs later
    return at < deadline(payment)


def lapsed_admissions(makerspace_id):
    """Applications whose plan closed and whose time to pay has passed. Reopening the plan restores them."""
    from apps.makerspaces.models import Makerspace, MembershipRequest

    now = timezone.now()
    space = Makerspace.objects.only("timezone").get(pk=makerspace_id)
    today = local_day_bounds(space, to_local(space, now).date())[0]
    return MembershipRequest.objects.filter(
        Q(admission_payment__due_at__isnull=True) | Q(admission_payment__due_at__lt=today),
        admission_payment__created_at__lte=now - PROMISE,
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
