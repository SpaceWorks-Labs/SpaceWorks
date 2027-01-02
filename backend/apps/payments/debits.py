"""A bank debit the payer started but the bank has not yet answered (decision 2319).

Money committed counts from that moment: nothing cancels the charge while the debit is coming,
and a failed debit (`payment.failed`) ends it.
"""
from datetime import datetime, timezone as dt_timezone

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_makerspace
from apps.operations.notifications_p2 import scoped
from apps.payments.models import Payment

STARTED = "payment.debit_started"
_STATES = (STARTED, "payment.failed")


def _history(makerspace_id):
    return scoped(AuditLog, makerspace_id).filter(
        action__in=_STATES, target_type="payments.payment").order_by("pk")


def started_at(payment):
    """When the debit that is still coming (or has since cleared) was started; None without one."""
    last = _history(payment.makerspace_id).filter(target_id=str(payment.pk)).last()
    if last is None or last.action != STARTED:
        return None
    at = (last.meta or {}).get("at")
    return datetime.fromtimestamp(at, dt_timezone.utc) if at else last.created_at


def pending(payment):
    return payment.status == Payment.Status.PENDING and started_at(payment) is not None


def pending_ids(makerspace_id):
    """Charges of this space whose last debit news is "started"; callers filter on their own status."""
    last = dict(_history(makerspace_id).values_list("target_id", "action"))
    return [int(target) for target, action in last.items() if action == STARTED]


def record_started(payment_id, makerspace_id, at=0):
    """Once per debit. `at` is the provider's time in epoch seconds."""
    with transaction.atomic():
        lock_makerspace(makerspace_id, role="write")
        payment = Payment.objects.select_for_update(of=("self",)).filter(
            pk=payment_id, makerspace_id=makerspace_id, status=Payment.Status.PENDING).first()
        if payment is not None and started_at(payment) is None:
            audit.record(None, "payment.debit_started", makerspace=payment.makerspace, target=payment,
                         meta={"at": int(at or timezone.now().timestamp())})


def record_started_for_session(makerspace_id, session_id, at=0):
    """A hosted page completed without the money yet: a delayed debit has started."""
    payment_id = Payment.objects.filter(
        makerspace_id=makerspace_id, provider=Payment.Provider.STRIPE, stripe_checkout_session_id=session_id,
    ).values_list("pk", flat=True).first()
    if payment_id is not None:
        record_started(payment_id, makerspace_id, at)


def note_failed(payment_id, makerspace_id, intent_id):
    """The poll found a started debit's intent unpaid again: its webhook was lost."""
    from apps.payments.failure_notifications import record_payment_failure

    with transaction.atomic():
        lock_makerspace(makerspace_id, role="write")
        payment = Payment.objects.select_for_update(of=("self",)).filter(
            pk=payment_id, makerspace_id=makerspace_id).first()
        if payment is not None and pending(payment):
            record_payment_failure(payment, event_id=f"poll:{payment.pk}:{intent_id}", provider="stripe",
                                   debit_intent=intent_id)
