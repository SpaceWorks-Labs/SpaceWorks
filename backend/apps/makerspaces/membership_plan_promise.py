"""A price promised while the plan was open (decision 2298).

Closing a plan stops new requests, not charges already raised: the applicant may pay and join
until the later of 14 days after the charge was raised and the end of its due day on the space's
clock (decision 2314). A closed space takes no money at all.
"""
from datetime import datetime, timedelta, timezone as dt_timezone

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
        at = paid_at(payment, at)  # paid in time, even when it is recorded or activated later
    return at < deadline(payment)


def pay_by(row):
    """The last moment to pay while the plan is closed; None when there is nothing to be told."""
    payment = row.admission_payment if row.admission_payment_id else None
    if (row.state != "awaiting_payment" or payment is None or payment.status != "pending"
            or row.selected_plan_id is None or row.selected_plan.join_mode != "closed"
            or space_closed(row.makerspace) or not promise_holds(row, payment)):
        return None
    end = deadline(payment) - timedelta(seconds=1)
    return min(end, row.expires_at) if row.expires_at else end


def space_closed(makerspace):
    """Activation refuses a closed space, so it must take no money either."""
    from apps.makerspaces.membership_admission_settings import settings_for
    from apps.makerspaces.platform import module_enabled

    return module_enabled(makerspace, "membership") and settings_for(makerspace).join_mode == "closed"


def paid_at(payment, fallback):
    """When the money was paid: a desk entry's received date, the provider's time, else when the
    charge was first recorded as settled. Never the row's last write."""
    from apps.audit.models import AuditLog
    from apps.operations.notifications_p2 import scoped

    receipt = payment.manual_settlements.filter(amended_by__isnull=True).first()
    if receipt is not None:
        return receipt.received_at
    entry = scoped(AuditLog, payment.makerspace_id).filter(
        action__in=("payment.paid_online", "payment.waived"), target_type=payment._meta.label_lower,
        target_id=str(payment.pk)).order_by("pk").first()
    if entry is None:
        return fallback
    provider_time = (entry.meta or {}).get("paid_at")
    return datetime.fromtimestamp(provider_time, dt_timezone.utc) if provider_time else entry.created_at


def lapsed_for(payment, at):
    """Whether `payment` is an admission charge of a closed plan whose time had passed at `at`."""
    from apps.makerspaces.models import MembershipRequest

    row = MembershipRequest.objects.filter(
        admission_payment=payment, makerspace_id=payment.makerspace_id, state="awaiting_payment",
    ).select_related("selected_plan").first()
    if row is None:
        return False
    if space_closed(payment.makerspace):
        return True
    return bool(row.selected_plan) and row.selected_plan.join_mode == "closed" and at >= deadline(payment)


def lapsed_admissions(makerspace_id):
    """Applications that must not be paid now: the space is closed, or the plan closed and the time to
    pay has passed. Reopening restores them."""
    from apps.makerspaces.models import Makerspace, MembershipRequest

    now = timezone.now()
    space = Makerspace.objects.get(pk=makerspace_id)
    if space_closed(space):
        return MembershipRequest.objects.filter(makerspace_id=makerspace_id, state="awaiting_payment")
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


def tell_unpaid_admissions(plan):
    """Sent when `plan` closes, to everyone who can still pay and join."""
    from apps.makerspaces.membership_admission_notifications import notify_admission

    for row in unpaid_admissions(plan):
        notify_admission(row, "plan_pay_by")


def cancel_unpaid_admissions(actor, plan):
    """Staff's choice after closing a plan. Caller holds the space lock and has checked authority.

    Closing the application cancels its charge, which also closes an open checkout page.
    """
    from apps.makerspaces.membership_admission_notifications import notify_admission
    from apps.makerspaces.membership_admission_payments import close_admission

    for row in unpaid_admissions(plan).select_for_update(of=("self",)).order_by("pk"):
        close_admission(actor, row)
        notify_admission(row, "plan_closed")
