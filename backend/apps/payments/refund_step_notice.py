"""Finance staff hear about a refund that nobody was offered: a step that keeps failing, and a
cancellation that owes nothing only because money went back without saying for which place.

Neither has a refund case to show, so an audit row on the charge and one notice stand for it."""

import logging
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.payments.models import Payment

logger = logging.getLogger(__name__)
#: The sweep runs every hour. One failure may be a short fault; the next one in a row is told.
FAILURES = 2
FORGET_AFTER = 6 * 60 * 60
REPORT_EVERY = timedelta(days=7)


def _charges(space, *, registration_id=None, **charge):
    """A registration may have paid a ticket change only: then that order holds its charge."""
    rows = Payment.objects.filter(makerspace=space, **charge)
    if registration_id is None:
        return rows
    from apps.events.models import EventOrder

    changes = EventOrder.objects.filter(makerspace=space, source_registration_id=registration_id,
                                        kind=EventOrder.Kind.TYPE_CHANGE, status=EventOrder.Status.PAID)
    return rows.filter(
        Q(subject_type=Payment.SubjectType.EVENT_REGISTRATION, subject_id=registration_id)
        | Q(subject_type=Payment.SubjectType.EVENT_ORDER, subject_id__in=changes.values("pk")))


def step_failed(space, **charge):
    """Count one failed attempt of the sweep; from the second in a row staff are told, once a week.
    `charge`: the filters that find it, or `registration_id`. Nothing here may stop the sweep."""
    named = ":".join(str(charge[key]) for key in sorted(charge))
    try:
        key = f"refund-step-failed:{space.pk}:{named}"
        failures = (cache.get(key) or 0) + 1
        cache.set(key, failures, timeout=FORGET_AFTER)
        if failures < FAILURES:
            return
        payment = _charges(space, **charge).order_by("-programme_generation", "-pk").first()
        if payment is not None:
            _tell(payment.pk, failed_step=True)
    except Exception as exc:
        logger.error("refund_step_notice_failed", extra={"charge": named, "failure_type": type(exc).__name__})


def not_offered(payment, *, actor):
    """A cancellation would owe money, but refunds without a place already cover it."""
    _tell(payment.pk, actor=actor)


@transaction.atomic
def _tell(payment_id, *, actor=None, failed_step=False):
    from apps.core.lock_order import lock_audited_rows
    from apps.payments.notifications_l5 import notify_refund_needs_check

    payment = lock_audited_rows(Payment.objects.select_related("makerspace").filter(pk=payment_id),
                                role="write", of=("self",)).get()
    if failed_step and AuditLog.objects.filter(
            makerspace_id=payment.makerspace_id, action="payment.refund_step_failed", target_type="payments.payment",
            target_id=str(payment.pk), created_at__gt=timezone.now() - REPORT_EVERY).exists():
        return
    if failed_step:
        entry = audit.record(None, "payment.refund_step_failed", makerspace=payment.makerspace, target=payment,
                             meta={"payment_id": payment.pk})
    else:
        entry = audit.record(actor, "payment.refund_not_offered", makerspace=payment.makerspace, target=payment,
                             meta={"payment_id": payment.pk})
    notify_refund_needs_check(payment, entry.pk)
