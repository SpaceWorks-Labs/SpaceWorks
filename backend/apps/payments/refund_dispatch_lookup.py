"""A refund that was already sent once is asked about before anything else is done with it."""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.payments.models import Refund
from apps.payments.resolution import source_for_payment

logger = logging.getLogger("apps.payments.services_refunds")
# One empty list never releases money: a second one, at least this much later, must agree.
CONFIRM_AFTER = timedelta(hours=1)


def follow_sent_refund(refund, *, actor, now, window):
    """(refund, failed) once this attempt is decided; None when the same request may be sent again.

    `window` is the life of the provider's key: nothing is sent after it has passed since the FIRST
    send, and nothing is released before it has passed since the LAST one."""
    from apps.payments.services_refunds import settle_refund

    if refund.last_sent_at is None:  # sent before this was recorded
        refund.last_sent_at = refund.dispatch_attempted_at
        Refund.objects.filter(pk=refund.pk, last_sent_at__isnull=True).update(last_sent_at=refund.last_sent_at)
    resend_closed = now - (refund.first_sent_at or refund.created_at) >= window
    readable, found = look_up_sent_refund(refund, actor=actor, now=now, window_elapsed=resend_closed)
    if not readable:
        refund.refresh_from_db()
        return refund, refund.status == Refund.Status.FAILED
    if found is not None:
        external_id, status = found
        settled = settle_refund(refund, external_refund_id=external_id, status=status, actor=actor)
        return settled, settled.status == Refund.Status.FAILED
    if not resend_closed:
        return None
    silent = now - refund.last_sent_at >= window
    if silent and refund.not_found_at and now - refund.not_found_at >= CONFIRM_AFTER:
        refund = settle_refund(refund, external_refund_id=None, status=Refund.Status.FAILED, actor=actor,
                               only_current_attempt=True)
        return refund, refund.status == Refund.Status.FAILED
    _back_off(refund, actor, now, "provider_key_window_elapsed",
              **({"not_found_at": now} if silent and not refund.not_found_at else {}))
    refund.refresh_from_db()
    return refund, False


def look_up_sent_refund(refund, *, actor, now, window_elapsed):
    """(readable, found): `found` is None when a complete listing does not know this refund."""
    from apps.payments_rail.failure_log import log_provider_failure
    from apps.payments_rail.provider_poll import find_refund

    try:
        return True, find_refund(refund, source_for_payment(refund.payment), True)
    except Exception as exc:
        # Back off an unreadable lookup without authorizing a new provider request.
        log_provider_failure(logger, "payment_refund_recovery_lookup_unverified", exc, refund_id=refund.pk)
        _back_off(refund, actor, now, "provider_key_window_elapsed" if window_elapsed else "provider_lookup_unverified")
        return False, None


def _back_off(refund, actor, now, reason, **marks):
    with transaction.atomic():
        if not Refund.objects.filter(
            pk=refund.pk, dispatch_requested=True, status=Refund.Status.PENDING,
            external_refund_id=refund.external_refund_id, dispatch_attempted_at=refund.dispatch_attempted_at,
        ).update(dispatch_attempted_at=max(now, timezone.now()), **marks):
            return
        payment = refund.payment
        # Once per reason: an unreadable provider is asked again for as long as it takes.
        if not AuditLog.objects.filter(
            makerspace_id=payment.makerspace_id, target_type="payments.payment", target_id=str(payment.pk),
            action="payment.refund_dispatch_blocked", meta__refund_id=refund.pk, meta__reason=reason,
        ).exists():
            audit.record(actor, "payment.refund_dispatch_blocked", makerspace=payment.makerspace, target=payment,
                         meta={"refund_id": refund.pk, "provider": refund.provider, "reason": reason})


def _cases_refunds(payment, case_ids=None):
    """Ids of the refunds staff approved for those cases (for any case of the charge when None)."""
    rows = AuditLog.objects.filter(
        makerspace_id=payment.makerspace_id, target_type="payments.payment", target_id=str(payment.pk),
        action="payment.refund_case_approved")
    return {meta.get("refund_id") for meta in rows.values_list("meta", flat=True)
            if case_ids is None or meta.get("case_id") in case_ids}


def flag_duplicate_refund(refund, *, actor):
    """A released refund arrived after all and the same thing was paid again: staff are told.

    A refund that left a case is paid twice when that case has any other refund that counts, of
    whatever amount and however old; a refund of another case is no duplicate. Without a case, the same
    amount sent again outside any case is one. More than the charge is always flagged."""
    from apps.payments.models import RefundCase
    from apps.payments.notifications_l5 import notify_refund_needs_check
    from apps.payments.refund_places import name_from_case
    from apps.payments.refund_policy import capture_for_refund, refund_principal
    from apps.payments.services_refund_cases import release_rows

    payment = refund.payment
    releases = {}
    for meta, when in release_rows(refund):
        releases.setdefault(meta.get("case_id"), (meta, when))
    case_ids = set(releases)
    others = Refund.objects.filter(
        payment=payment, capture_payment_key=refund.capture_payment_key, status__in=Refund.COUNTED_STATUSES,
        amended_by__isnull=True,
    ).exclude(pk=refund.pk).order_by("pk")
    again = None
    if case_ids:
        theirs = _cases_refunds(payment, case_ids) - {refund.pk}
        again = others.filter(Q(pk__in=theirs) | Q(amends_id__in=theirs)).first()
    elif refund.last_sent_at:
        theirs = _cases_refunds(payment)
        again = others.filter(amount=refund.amount, created_at__gt=refund.last_sent_at).exclude(
            Q(pk__in=theirs) | Q(amends_id__in=theirs)).first()
    case = None
    if again is not None and case_ids:
        case = RefundCase.objects.filter(pk__in=case_ids, payment=payment).order_by("pk").first()
        if case is not None and case.refund_id != refund.pk:
            # The case points at the newer refund now.
            name_from_case(refund, case, releases[case.pk], actor=actor)
    if again is None:
        capture = None
        if refund.capture_payment_key:  # a separate capture is compared with its own money
            capture = capture_for_refund(payment, refund.capture_payment_key)
            if capture is None:
                return
        if Refund.counted_total(payment, capture=capture) <= refund_principal(payment, capture):
            return
    if case is None:
        audit.record(actor, "payment.refund_duplicate", makerspace=payment.makerspace, target=payment,
                     meta={"payment_id": payment.pk, "refund_id": refund.pk, "amount": str(refund.amount),
                           "currency": refund.currency})
        notify_refund_needs_check(payment, f"duplicate:{refund.pk}")
        return
    # A case still open for this very refund asks for money that has now gone back: say so.
    waiting = RefundCase.objects.filter(payment=payment, refund_id=refund.pk,
                                        status__in=RefundCase.ACTIVE_STATUSES).values_list("pk", flat=True).first()
    if waiting is None:
        audit.record(actor, "payment.refund_duplicate", makerspace=payment.makerspace, target=payment,
                     meta={"payment_id": payment.pk, "refund_id": refund.pk, "amount": str(refund.amount),
                           "currency": refund.currency, "case_id": case.pk})
        notify_refund_needs_check(payment, f"duplicate:{refund.pk}")
        return
    audit.record(actor, "payment.refund_duplicate", makerspace=payment.makerspace, target=payment,
                 meta={"payment_id": payment.pk, "refund_id": refund.pk, "amount": str(refund.amount),
                       "currency": refund.currency, "case_id": case.pk, "open_case_id": waiting})
    notify_refund_needs_check(payment, f"duplicate:{refund.pk}")
