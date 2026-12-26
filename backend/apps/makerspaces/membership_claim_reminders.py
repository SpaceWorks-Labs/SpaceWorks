"""After a payment was kept because money may be on its way: end the charge, or ask staff again.

An application is held until staff decide, so they hear about it weekly (backend-B05-r12 F3).
"""
import logging
from datetime import timedelta

from django.db.models import Q

from apps.accounts import rbac
from apps.operations.cloud_jobs import bounded, rotation
from apps.payments.models import Payment, PaymentClaim, SettlementConfirmation

logger = logging.getLogger(__name__)
WEEK = timedelta(days=7)


def cancel_left_behind(*, limit, counts):
    """The charge of a closed application or an ended membership was only kept for the money on its way;
    once staff reject the claim or the bank debit fails nothing is coming, so it is cancelled like any
    other. Until then it would remind the person and keep them from deleting their account."""
    from apps.makerspaces.membership_left_charges import over
    from apps.makerspaces.models import MembershipRequest
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.payments.reconciliation import cancel_pending
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    closed = MembershipRequest.objects.filter(admission_managed=True, state__in=("expired", "canceled", "revoked"))
    rows = rbac.scope_for_scheduled_work(Payment.objects.all()).filter(
        over() | Q(subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST, subject_id__in=closed.values("pk")),
        status=Payment.Status.PENDING, makerspace_id__in=live_space_ids("membership"),
    ).select_related("makerspace")
    label = "membership-charges:left"
    # In turn: a charge that is kept, or fails, stays due and must not hold back the ones behind it.
    for row in bounded.page(rotation.turn(rows, label, limit), label):
        with fanout_tenant_write(row.makerspace_id, operation="membership_admission_release",
                                 counts=counts) as allowed:
            if not allowed:
                continue
            try:  # keeps it while money is still on its way, and asks again under the lock: they may be back
                cancel_pending(makerspace=row.makerspace, subject_type=row.subject_type,
                               subject_id=row.subject_id, actor=None, payment_id=row.pk,
                               may_cancel=rows.filter(pk=row.pk).exists)
            except Exception:  # noqa: BLE001 -- one charge never stops the others
                logger.exception("membership_left_charge_failed", extra={"payment_id": row.pk})


def remind_undecided(*, now, limit, counts):
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.payments.notifications_l5 import remind_claim, remind_confirmation
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    open_admission = dict(payment__subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST,
                          payment__status=Payment.Status.PENDING,
                          payment__makerspace_id__in=live_space_ids("membership"), created_at__lte=now - WEEK)
    # A claim waiting for its second person is reminded through that proposal.
    waiting = (
        ("claim", remind_claim, rbac.scope_for_scheduled_work(PaymentClaim.objects.all()).filter(
            status=PaymentClaim.Status.SUBMITTED, **open_admission)),
        ("confirmation", remind_confirmation, rbac.scope_for_scheduled_work(
            SettlementConfirmation.objects.all(), field="payment__makerspace_id").filter(
            status=SettlementConfirmation.Status.AWAITING, **open_admission)),
    )
    for name, remind, rows in waiting:
        label = f"membership-payments:{name}"
        for row in bounded.page(rotation.turn(rows.select_related("payment__makerspace"), label, limit), label):
            with fanout_tenant_write(row.payment.makerspace_id, operation="membership_admission_expiry",
                                     counts=counts) as allowed:
                if not allowed:
                    continue
                try:
                    remind(row, (now - row.created_at) // WEEK)  # one notice per row and week
                except Exception:  # noqa: BLE001 -- one notice never stops the others
                    logger.exception("membership_undecided_reminder_failed", extra={"row_id": row.pk})


def after_the_sweep(*, now, limit, counts):
    """Both, each on its own: neither hides the other or the results of the admission sweep."""
    for name, run in (("cancel_left_behind", lambda: cancel_left_behind(limit=limit, counts=counts)),
                      ("remind_undecided", lambda: remind_undecided(now=now, limit=limit, counts=counts))):
        try:
            run()
        except Exception:  # noqa: BLE001
            logger.exception("membership_claim_step_failed", extra={"step": name})
