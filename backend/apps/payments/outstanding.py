"""The one rule for "this open charge can no longer be collected" (decision 2412).

Every total and staff queue of money owed uses it, so they agree. It only reads: the ledger row stays
pending, and staff still find it under all payments, where they can waive it or record money they
already hold. It rests on what already refuses a checkout (`checkout_subject`): a cancelled
registration, event or booking, a registration without a place, a membership that is over and an
application that is closed or whose time to pay has passed.

Money that may already be on its way is always still owed: an open "I've paid" claim, a settlement
waiting for its second person, a bank debit and an unresolved capture.

Cost per call: one query. Only when that finds something: one more per space for bank debits, and a
few per space with open application charges. Never one per charge.
"""
from django.db.models import BooleanField, Case, Exists, OuterRef, Q, Value, When

from apps.payments import debits
from apps.payments.checkout_subject import (
    PaymentMembershipOver,
    PaymentPlanClosed,
    PaymentSubjectCancelled,
    cancelled_bookings,
    cancelled_registrations,
    unplaced_registrations,
)
from apps.payments.models import Payment, PaymentCaptureFlag, PaymentClaim, SettlementConfirmation
from apps.separability.tombstones import app_is_tombstoned


def _closed():
    """What the database can tell by itself; a lapsed application needs the space's own clock."""
    from apps.makerspaces.membership_left_charges import dead_unpaid

    space, subject = OuterRef("makerspace_id"), OuterRef("subject_id")
    closed = Q(dead_unpaid())  # over, or an application that expired or was cancelled or revoked
    if not app_is_tombstoned("events"):
        kind = Payment.SubjectType.EVENT_REGISTRATION
        closed |= Q(Exists(cancelled_registrations(space).filter(pk=subject)), subject_type=kind)
        closed |= Q(Exists(unplaced_registrations(space).filter(pk=subject)), subject_type=kind)
    if not app_is_tombstoned("bookings"):
        closed |= Q(Exists(cancelled_bookings(space).filter(pk=subject)), subject_type=Payment.SubjectType.BOOKING)
    return closed


def _money_under_way():
    own = OuterRef("pk")
    return (Q(Exists(PaymentClaim.objects.filter(payment_id=own, status__in=PaymentClaim.OPEN_STATUSES)))
            | Q(Exists(SettlementConfirmation.objects.filter(
                payment_id=own, status=SettlementConfirmation.Status.AWAITING)))
            | Q(Exists(PaymentCaptureFlag.objects.filter(payment_id=own, resolution=""))))


def uncollectable_ids(payments):
    """Ids of the pending charges in `payments` that nobody can pay any more."""
    from apps.makerspaces.membership_plan_promise import lapsed_admissions

    closed = _closed()
    rows = list(payments.filter(status=Payment.Status.PENDING)
                .filter(closed | Q(subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST))
                .exclude(_money_under_way())
                .annotate(gone=Case(When(closed, then=Value(True)), default=Value(False), output_field=BooleanField()))
                .order_by().values_list("pk", "makerspace_id", "subject_type", "subject_id", "gone"))
    result = set()
    for space_id in {row[1] for row in rows}:
        here = [row for row in rows if row[1] == space_id]
        applications = {subject for _pk, _space, kind, subject, gone in here
                        if kind == Payment.SubjectType.MEMBERSHIP_REQUEST and not gone}
        lapsed = set(lapsed_admissions(space_id).filter(pk__in=applications).values_list("pk", flat=True)
                     ) if applications else set()
        ids = {pk for pk, _space, kind, subject, gone in here
               if gone or (kind == Payment.SubjectType.MEMBERSHIP_REQUEST and subject in lapsed)}
        if ids:
            result |= ids - set(debits.pending_ids(space_id))
    return result


def collectable(payments):
    """`payments` without the charges nobody can pay any more. Paid, waived and cancelled rows all stay."""
    ids = uncollectable_ids(payments)
    return payments.exclude(pk__in=ids) if ids else payments


def to_collect(payments, status, due_state=None):
    """A staff list asked for what is still to pay leaves them out; any other list keeps every row."""
    return collectable(payments) if status == Payment.Status.PENDING or due_state else payments


def closed_text(payment):
    """Why nobody can pay a charge that `uncollectable_ids` named, in the words checkout already uses."""
    if payment.subject_type == Payment.SubjectType.MEMBERSHIP_REQUEST:
        refusal = PaymentPlanClosed()
    elif payment.subject_type in (Payment.SubjectType.MAKERSPACE_MEMBERSHIP, Payment.SubjectType.MEMBERSHIP_TERM,
                                  Payment.SubjectType.MEMBERSHIP_TERM_START):
        refusal = PaymentMembershipOver()
    else:
        refusal = PaymentSubjectCancelled()
    return str(refusal.detail["detail"])
