"""Release the open charge of a cancelled registration or booking whose own release failed or never ran."""
import logging

from django.db.models import Q

from apps.operations.cloud_jobs import rotation
from apps.payments import unplaced_checkout
from apps.payments.checkout_subject import cancelled_bookings, cancelled_registrations
from apps.payments.models import Payment
from apps.payments.reconciliation import cancel_pending
from apps.payments.refund_cancellation import record_pending_release_failure

logger = logging.getLogger(__name__)


def _registrations(space, here):
    from apps.events.models import EventRegistration
    from apps.events.refund_sweep import cancelled_events

    rows = cancelled_registrations(space.pk)
    return rows if here is None else rows.filter(
        Q(status=EventRegistration.Status.CANCELLED, cancelled_at__gte=here)
        | Q(event__in=cancelled_events(space, since=here)))


def _bookings(space, here):
    rows = cancelled_bookings(space.pk)
    return rows if here is None else rows.filter(cancelled_at__gte=here)


def release_cancelled_charges(space, *, limit, counts, events_live, bookings_live, here=None):
    """`here`: when the space came to this server by a move or a restore; what ended before is left to staff."""
    subjects = Q(pk__in=[])
    if events_live:
        unplaced_checkout.sweep(space, counts)
        subjects |= Q(subject_type=Payment.SubjectType.EVENT_REGISTRATION,
                      subject_id__in=_registrations(space, here).values("pk"))
    if bookings_live:
        subjects |= Q(subject_type=Payment.SubjectType.BOOKING, subject_id__in=_bookings(space, here).values("pk"))
    # In turn: a charge the provider will not release stays pending and must not hide the later ones.
    rows = Payment.objects.filter(subjects, makerspace=space, status=Payment.Status.PENDING)
    ids = rotation.take(rows, f"release-cancelled:{space.pk}", limit)
    pending = list(Payment.objects.filter(pk__in=ids).order_by("pk").values_list("subject_type", "subject_id"))
    for subject_type, subject_id in pending:
        params = dict(makerspace=space, subject_type=subject_type, subject_id=subject_id, actor=None)
        try:
            # Asked again under the locks: the person may have their place back.
            payment = cancel_pending(**params, pending_only=True, may_cancel=rows.filter(
                subject_type=subject_type, subject_id=subject_id).exists)
            if payment is not None:
                counts["released" if payment.status == Payment.Status.CANCELED else "failed"] += 1
        except Exception:
            counts["failed"] += 1
            record_pending_release_failure(**params)
            logger.exception("payment_release_retry_failed", extra={
                "subject_type": subject_type, "subject_id": subject_id, "makerspace_id": space.pk,
            })
