"""Refuse to expose an online rail for a cancelled subject."""

from collections import defaultdict

from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import APIException

from apps.payments import debits
from apps.payments.models import Payment
from apps.separability.tombstones import app_is_tombstoned


class PaymentSubjectCancelled(APIException):
    status_code = 409
    default_code = "payment_subject_cancelled"

    def __init__(self):
        super().__init__({
            "detail": gettext("This charge cannot be paid because its registration or booking was cancelled."),
            "code": self.default_code,
        })


class PaymentPlanClosed(PaymentSubjectCancelled):
    default_code = "membership_plan_closed_unpaid"

    def __init__(self):
        APIException.__init__(self, {
            "detail": gettext("The time to pay is over. Do not pay. Cancel this application, or ask the space."),
            "code": self.default_code,
        })


class PaymentDebitPending(PaymentSubjectCancelled):
    default_code = "membership_bank_payment_pending"

    def __init__(self):
        APIException.__init__(self, {
            "detail": gettext("Your bank payment is on its way. Do not pay again."),
            "code": self.default_code,
        })


def cancelled_registrations(makerspace_id):
    from apps.events.models import Event, EventRegistration

    return EventRegistration.objects.filter(event__makerspace_id=makerspace_id).filter(
        Q(event__status=Event.Status.CANCELLED) | Q(status=EventRegistration.Status.CANCELLED)
    )


def cancelled_bookings(makerspace_id):
    from apps.bookings.models import Booking

    return Booking.objects.filter(space__makerspace_id=makerspace_id, status=Booking.Status.CANCELLED)


def _cancelled_subjects(makerspace_id, subject_type):
    if subject_type == Payment.SubjectType.EVENT_REGISTRATION and not app_is_tombstoned("events"):
        return cancelled_registrations(makerspace_id)
    if subject_type == Payment.SubjectType.BOOKING and not app_is_tombstoned("bookings"):
        return cancelled_bookings(makerspace_id)
    if subject_type == Payment.SubjectType.MEMBERSHIP_REQUEST:
        from apps.makerspaces.membership_plan_promise import unpayable_admissions

        return unpayable_admissions(makerspace_id)
    return None


def subject_is_cancelled(payment):
    cancelled = _cancelled_subjects(payment.makerspace_id, payment.subject_type)
    return cancelled is not None and cancelled.filter(pk=payment.subject_id).exists()


def cancelled_pending_payment_ids(payments):
    groups = defaultdict(list)
    for payment in payments:
        if payment.status == Payment.Status.PENDING:
            groups[(payment.makerspace_id, payment.subject_type)].append(payment)
    result = set()
    for (makerspace_id, subject_type), rows in groups.items():
        cancelled = _cancelled_subjects(makerspace_id, subject_type)
        if cancelled is not None:
            keys = {row.subject_id for row in rows}
            closed = set(cancelled.filter(pk__in=keys).values_list("pk", flat=True))
            result.update(row.pk for row in rows if row.subject_id in closed)
    return result


def require_recordable_subject(payment, received_at=None):
    """A desk entry is judged by when the money was received, not by when it is typed in."""
    if payment.subject_type != Payment.SubjectType.MEMBERSHIP_REQUEST:
        return
    from apps.makerspaces.membership_plan_promise import lapsed_for

    if debits.pending(payment):  # a second payment, and a later receipt date over the debit's own
        raise PaymentDebitPending()
    from apps.payments.settlement_supersede import confirming

    # Only a new desk entry can be refused as late: refusing to confirm what the member already said
    # they sent would leave the space holding money with no record and no refund case.
    if not confirming() and lapsed_for(payment, received_at or timezone.now()):
        raise PaymentPlanClosed()


def require_payable_subject(payment):
    if payment.subject_type == Payment.SubjectType.MEMBERSHIP_REQUEST and debits.pending(payment):
        raise PaymentDebitPending()
    if subject_is_cancelled(payment):
        if payment.subject_type == Payment.SubjectType.MEMBERSHIP_REQUEST:
            raise PaymentPlanClosed()
        raise PaymentSubjectCancelled()
