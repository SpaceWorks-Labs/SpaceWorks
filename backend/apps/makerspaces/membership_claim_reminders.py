"""Staff hear again, weekly, about an admission payment nobody has decided (backend-B05-r12 F3).

The application is held until they decide, so one notice is not enough.
"""
from datetime import timedelta

from apps.accounts import rbac
from apps.payments.models import Payment, PaymentClaim, SettlementConfirmation

WEEK = timedelta(days=7)


def cancel_left_behind(*, limit, counts):
    """A closed application's charge was only kept for the money on its way; once staff reject the
    claim or the bank debit fails nothing is coming, so it is cancelled like any other."""
    from apps.makerspaces.models import MembershipRequest
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.payments.reconciliation import cancel_pending
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    rows = rbac.scope_for_scheduled_work(MembershipRequest.objects.all()).filter(
        admission_managed=True, state__in=("expired", "canceled", "revoked"),
        admission_payment__status=Payment.Status.PENDING, makerspace_id__in=live_space_ids("membership"),
    ).select_related("makerspace").order_by("pk")
    for row in rows[:limit]:
        with fanout_tenant_write(row.makerspace_id, operation="membership_admission_release",
                                 counts=counts) as allowed:
            if allowed:  # keeps it while money is still on its way
                cancel_pending(makerspace=row.makerspace, subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST,
                               subject_id=row.pk, actor=None)


def remind_undecided(*, now, limit, counts):
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.payments.notifications_l5 import remind_claim, remind_confirmation
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    open_admission = dict(payment__subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST,
                          payment__status=Payment.Status.PENDING,
                          payment__makerspace_id__in=live_space_ids("membership"), created_at__lte=now - WEEK)
    # A claim waiting for its second person is reminded through that proposal.
    waiting = (
        (remind_claim, rbac.scope_for_scheduled_work(PaymentClaim.objects.all()).filter(
            status=PaymentClaim.Status.SUBMITTED, **open_admission)),
        (remind_confirmation, rbac.scope_for_scheduled_work(
            SettlementConfirmation.objects.all(), field="payment__makerspace_id").filter(
            status=SettlementConfirmation.Status.AWAITING, **open_admission)),
    )
    for remind, rows in waiting:
        for row in rows.select_related("payment__makerspace").order_by("pk")[:limit]:
            with fanout_tenant_write(row.payment.makerspace_id, operation="membership_admission_expiry",
                                     counts=counts) as allowed:
                if allowed:
                    remind(row, (now - row.created_at) // WEEK)  # one notice per row and week
