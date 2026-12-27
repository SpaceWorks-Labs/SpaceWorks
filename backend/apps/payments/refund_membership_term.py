"""X21 (L4): an approved membership refund ends the term it paid for.

Default on; staff keep the membership by ticking `keep_membership` on the approval. The
term is ended AFTER the approval commits, in its own transaction, so the term lock is
never taken while the Payment/RefundCase locks are held (the cancellation path takes
term then payment). An UPCOMING term that was paid early is cancelled the same way.
Ending goes through `cancel_term` without opening another refund case -- this approval
already decides the money -- and voids a still-pending renewal. The member's card stops
verifying because it reads the current term. Audited as `payment.refund_case_term_ended`.
Money moves only through the approved `RefundCase`, never here.
"""
import logging

from datetime import timedelta

from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.audit.services import record

from apps.payments.models import RefundCase

logger = logging.getLogger(__name__)


def end_term_after_commit(case, actor, *, term_id):
    transaction.on_commit(lambda: finish_term_end(case, term_id, actor))


def queue_term_end(case, payment, actor):
    if case.area != RefundCase.Area.MEMBERSHIP:
        return None
    from apps.payments.refund_policy_membership import term_for_payment
    term = term_for_payment(payment)
    if term is None or term.status != "active":
        return None
    record(actor, "payment.refund_case_term_end_queued", makerspace=payment.makerspace, target=case,
           meta={"term_id": term.pk})
    return term.pk


def finish_term_end(case, term_id, actor):
    from apps.makerspaces.membership_plan_services import cancel_term
    from apps.makerspaces.models import MembershipTerm
    from apps.payments.services_refund_cases import record_case
    from apps.tenant_migration.gate_runtime import tenant_write

    space_id = case.payment.makerspace_id
    statuses = _term_end_log(space_id, str(case.pk))
    try:
        with tenant_write(space_id), transaction.atomic():
            from apps.core.lock_order import lock_makerspaces
            lock_makerspaces((space_id,), role="write")
            term = MembershipTerm.objects.select_for_update().filter(pk=term_id, membership__makerspace_id=space_id).first()
            if statuses.filter(action="payment.refund_case_term_end_completed").exists():
                return False
            if term is not None and term.status == MembershipTerm.Status.ACTIVE:
                cancel_term(actor, term, reason="Membership refund approved", hold_charges=False)
                record_case(actor, "payment.refund_case_term_ended", case, term_id=term_id)
            record(actor, "payment.refund_case_term_end_completed", makerspace=case.payment.makerspace,
                   target=case, meta={"term_id": term_id})
            return True
    except Exception:
        logger.exception("refund_case_term_end_failed", extra={"case_id": case.pk, "term_id": term_id})
        from apps.core.closing_receipt import closing_receipt
        with closing_receipt(space_id) as receipt:
            if receipt.space is not None:  # a space being copied keeps the queued row; the sweep tries again
                record_case(actor, "payment.refund_case_term_end_failed", case, term_id=term_id)
                record(actor, "payment.refund_case_term_end_deferred", makerspace=case.payment.makerspace,
                       target=case, meta={"term_id": term_id})
        return False


def _term_end_log(space_id, case_id):
    return AuditLog.objects.filter(makerspace_id=space_id, target_type="payments.refundcase", target_id=case_id)


def retry_term_ends(space, *, limit):
    from apps.operations.cloud_jobs import bounded
    from apps.tenant_migration.space_history import only_from_here

    now = timezone.now()
    log = _term_end_log(space.pk, OuterRef("target_id"))
    # A move keeps the numbers of the old server in an entry, and after a restore the end may be missing from it.
    queued = only_from_here(AuditLog.objects.filter(
        makerspace=space, target_type="payments.refundcase", action="payment.refund_case_term_end_queued",
    ), "created_at").exclude(Exists(log.filter(action="payment.refund_case_term_end_completed"))).exclude(
        Exists(log.filter(action="payment.refund_case_term_end_deferred", created_at__gt=now - timedelta(minutes=15))),
    ).order_by("pk")
    for row in bounded.page(queued[:limit], f"membership-refund-term-ends:{space.pk}"):
        case = RefundCase.objects.select_related("payment__makerspace").filter(
            pk=row.target_id, payment__makerspace=space,
        ).first()
        if case is not None:
            finish_term_end(case, row.meta["term_id"], row.actor)
