"""A price promised while the plan was open (decision 2298).

Closing a plan stops new requests, not charges already raised: the applicant may pay and join
until the end of a day on the space's clock: the later of 14 days after the charge was raised and
its due day (decisions 2314, 2319). Money committed before then counts, whenever it reaches us.
A closed space takes no money at all.
"""
from datetime import datetime, timedelta, timezone as dt_timezone

from django.db.models import Q
from django.utils import timezone

from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.payments import debits
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES

PROMISE = timedelta(days=14)


def deadline(payment):
    """The instant the promise ends: the end of its last local day. The one rule the message, the
    screen and the checks all use. A due date may only make it later."""
    day = to_local(payment.makerspace, payment.created_at).date() + PROMISE
    if payment.due_at is not None:
        day = max(day, to_local(payment.makerspace, payment.due_at).date())
    return local_day_bounds(payment.makerspace, day)[1]


def last_moment(payment):
    """The deadline as it is told to people: a time on the last day, not the next midnight."""
    return deadline(payment) - timedelta(seconds=1)


def payable_until(row, payment):
    """The one instant after which nothing invites or takes money (decision 2333): the deadline for a
    closed plan, else the later of the application's expiry and the deadline."""
    end = deadline(payment)
    plan = row.selected_plan if row.selected_plan_id else None
    if (plan is not None and plan.join_mode == "closed") or not row.expires_at:
        return end
    return max(row.expires_at, end)


def time_known(payment):
    """Whether we know when the money was committed, rather than only when we saw it."""
    from apps.audit.models import AuditLog
    from apps.operations.notifications_p2 import scoped

    if payment.manual_settlements.exists() or debits.started_at(payment) is not None:
        return True
    return scoped(AuditLog, payment.makerspace_id).filter(
        action="payment.paid_online", target_type=payment._meta.label_lower, target_id=str(payment.pk),
        meta__has_key="paid_at").exists()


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
            or space_closed(row.makerspace) or debits.pending(payment) or not promise_holds(row, payment)):
        return None
    return last_moment(payment)


def space_closed(makerspace):
    """Activation refuses a closed space, so it must take no money either."""
    from apps.makerspaces.membership_admission_settings import settings_for
    from apps.makerspaces.platform import module_enabled

    return module_enabled(makerspace, "membership") and settings_for(makerspace).join_mode == "closed"


def paid_at(payment, fallback):
    """When the money was committed: a desk entry's received date, the start of a bank debit, the
    provider's time, else when the charge was first recorded as settled. Never the row's last write."""
    from apps.audit.models import AuditLog
    from apps.operations.notifications_p2 import scoped

    receipt = payment.manual_settlements.filter(amended_by__isnull=True).first()
    if receipt is not None:
        return receipt.received_at
    debit = debits.started_at(payment)
    if debit is not None:
        return debit
    entry = scoped(AuditLog, payment.makerspace_id).filter(
        action__in=("payment.paid_online", "payment.waived"), target_type=payment._meta.label_lower,
        target_id=str(payment.pk)).order_by("pk").first()
    if entry is None:
        return fallback
    provider_time = (entry.meta or {}).get("paid_at")
    return datetime.fromtimestamp(provider_time, dt_timezone.utc) if provider_time else entry.created_at


def lapsed_for(payment, at):
    """Whether `payment` is an admission charge whose time to be paid had passed at `at`."""
    from apps.makerspaces.models import MembershipRequest

    row = MembershipRequest.objects.filter(
        admission_payment=payment, makerspace_id=payment.makerspace_id, state="awaiting_payment",
    ).select_related("selected_plan").first()
    if row is None:
        return False
    if space_closed(payment.makerspace):
        return True
    return at >= payable_until(row, payment)


def lapsed_admissions(makerspace_id):
    """Applications whose time to pay is over, or whose space is closed. Not those with a bank debit
    on its way: they have paid as far as they can."""
    from apps.makerspaces.models import Makerspace, MembershipRequest

    now = timezone.now()
    space = Makerspace.objects.get(pk=makerspace_id)
    if space_closed(space):
        return MembershipRequest.objects.filter(
            makerspace_id=makerspace_id, state="awaiting_payment",
        ).exclude(admission_payment_id__in=debits.pending_ids(makerspace_id))
    today = to_local(space, now).date()
    return MembershipRequest.objects.filter(  # `payable_until` as a query
        Q(selected_plan__join_mode="closed") | Q(expires_at__isnull=True) | Q(expires_at__lte=now),
        Q(admission_payment__due_at__isnull=True)
        | Q(admission_payment__due_at__lt=local_day_bounds(space, today)[0]),
        admission_payment__created_at__lt=local_day_bounds(space, today - PROMISE)[0],
        makerspace_id=makerspace_id, state="awaiting_payment",
    ).exclude(admission_payment_id__in=debits.pending_ids(makerspace_id))


def unpayable_admissions(makerspace_id):
    """Every application that must not be invited or charged now: lapsed, or a debit is running."""
    from apps.makerspaces.models import MembershipRequest

    return lapsed_admissions(makerspace_id) | MembershipRequest.objects.filter(
        makerspace_id=makerspace_id, state="awaiting_payment",
        admission_payment_id__in=debits.pending_ids(makerspace_id))


def unpaid_admissions(plan):
    """Approved applications on a closed `plan` that were charged and have not paid yet."""
    from apps.makerspaces.models import MembershipRequest
    from apps.payments.checkout_coordination import settlement_pending_ids

    if plan.join_mode != "closed":
        return MembershipRequest.objects.none()
    return MembershipRequest.objects.filter(
        makerspace_id=plan.makerspace_id, selected_plan=plan, state="awaiting_payment",
        admission_payment__status="pending",
    ).exclude(admission_payment_id__in=debits.pending_ids(plan.makerspace_id)
    ).exclude(admission_payment_id__in=settlement_pending_ids(plan.makerspace_id))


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
