"""First-term debt and settlement-driven admission; the payment rail stays optional."""
from django.utils.translation import gettext
from apps.core.lock_order import lock_makerspace
from apps.operations.cloud_jobs import bounded, rotation

import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit import services as audit
from apps.accounts import rbac
from apps.makerspaces.membership_admission_settings import AdmissionError, ensure_join_allowed
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from apps.payments.availability import charge_tracking_enabled, online_payments_enabled
from apps.payments.models import Payment
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES, PAID_PAYMENT_STATUSES

logger = logging.getLogger(__name__)
CLOSED_UNFULFILLED = ("expired", "canceled", "revoked")
LATE_NEWS = timedelta(days=7)


def charge_admission(row, actor, policy):
    from apps.accounts.account_obligations import lock_obligation_owner
    row.user = lock_obligation_owner(row.user)
    if row.admission_payment_id:
        return Payment.objects.select_for_update().get(pk=row.admission_payment_id, makerspace=row.makerspace, member=row.user)
    plan = row.selected_plan
    if plan and (plan.makerspace_id != row.makerspace_id or not plan.is_active):
        raise AdmissionError("membership_plan_unavailable", gettext("The admission plan is no longer available."))
    from apps.makerspaces.membership_plan_policy import joining_fee_for
    fee, fee_currency = joining_fee_for(row.makerspace, policy, plan, row.user, rejoining=row.rejoining)
    row.charge_currency = plan.currency if plan else fee_currency
    from apps.makerspaces.membership_admission_pricing import admission_quote
    from apps.makerspaces.membership_plan_payment_mode import rail_allowed
    # #184 G8: when membership money is not tracked here, joining is free whatever the
    # payment timing -- nothing is recorded as owed, and the first term carries no price.
    current = admission_quote(row.makerspace, plan, fee, fee_currency,
                              free=not charge_tracking_enabled(row.makerspace, "membership"))
    row.first_term_amount = sum((line.net for line in current.lines if line.component == "dues"), 0)
    row.joining_fee = sum((line.net for line in current.lines if line.component == "joining_fee"), 0)
    row.save(update_fields=["first_term_amount", "joining_fee", "charge_currency"])
    amount = current.total
    if amount <= 0:
        return None
    from apps.managed_hosting.space_quotas import require_payment_capacity
    from apps.payments.services import create_payment
    require_payment_capacity(row.makerspace, amount, row.charge_currency)
    payment = create_payment(
        makerspace=row.makerspace, subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST,
        subject_id=row.pk, member=row.user, amount=amount, currency=row.charge_currency,
        created_by=actor, subject_label=f"Membership admission{': ' + plan.name if plan else ''}",
        pricing_snapshot=current.to_snapshot(),
    )
    row.admission_payment = payment
    from apps.makerspaces.membership_plan_promise import deadline
    if row.expires_at:  # decision 2314: the application outlives the time promised for paying
        row.expires_at = max(row.expires_at, deadline(payment))
    row.save(update_fields=["admission_payment", "expires_at"])
    if rail_allowed(plan) and online_payments_enabled(row.makerspace, "membership"):
        from apps.makerspaces.membership_payments import _schedule_checkout
        _schedule_checkout(payment)
    return payment


def owes_nothing(row, policy):
    """True when joining costs this applicant nothing (free plan, charges untracked, or a zero price)."""
    from apps.makerspaces.membership_plan_payment_mode import is_free
    from apps.makerspaces.membership_plan_policy import joining_fee_for
    plan = row.selected_plan
    if is_free(plan) or not charge_tracking_enabled(row.makerspace, "membership"):
        return True
    fee, _currency = joining_fee_for(row.makerspace, policy, plan, row.user, rejoining=row.rejoining)
    return (plan.amount if plan else 0) + fee <= 0


def activate_admission(actor, row):
    from apps.makerspaces.membership_activation import _activate_membership
    from apps.makerspaces.membership_plan_services import create_term

    if row.user is None or not row.user.is_active or row.user.access_status != "active":
        raise AdmissionError("membership_applicant_unavailable", gettext("The applicant account is no longer eligible."))
    if row.assigned_role is None or row.assigned_role.granted_actions:
        raise AdmissionError("membership_role_unavailable", gettext("Community admission requires a member role."))
    membership = _activate_membership(
        actor, row.makerspace, row.user, row.assigned_role,
        request=row, source="approval", skip_dues=True,
    )
    if row.selected_plan_id:
        create_term(actor, membership, row.selected_plan, price=row.first_term_amount,
                    joining_fee=row.joining_fee, admission_request=row)
    if row.user.is_walk_in and membership.can_refer:
        membership.can_refer = False
        membership.save(update_fields=["can_refer"])
    from apps.makerspaces import join_contract
    join_contract.on_membership_activated(membership)  # decision 975: lanes C (answers) and D (photo) subscribe
    return membership


def resume_after_payment(payment_id):
    from apps.tenant_migration.gate_runtime import tenant_write

    payment = Payment.objects.filter(pk=payment_id, subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST).first()
    if payment is None:
        return None
    with tenant_write(payment.makerspace_id):
        makerspace = lock_makerspace(payment.makerspace_id, role="write")
        row = MembershipRequest.objects.select_for_update().filter(
            pk=payment.subject_id, makerspace=makerspace, admission_payment=payment, admission_managed=True,
        ).first()
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        if row is None or payment.status not in PAID_OR_WAIVED_PAYMENT_STATUSES:
            return None
        if row.state in CLOSED_UNFULFILLED:
            open_admission_refund(payment)
            return row
        if row.state != "awaiting_payment":
            return None
        return _complete_paid_admission(row, payment, now=timezone.now())


def _complete_paid_admission(row, payment, *, now):
    from apps.accounts.account_obligations import AccountDeletionPending
    from apps.makerspaces.guards import require_module
    from apps.makerspaces.membership_admission import advance

    from apps.makerspaces.membership_plan_promise import deadline, paid_at
    # Decision 2319: judged by when the money was committed, not by when it is processed here.
    expired = row.expires_at and paid_at(payment, now) >= max(row.expires_at, deadline(payment))
    if expired:
        audit.record(None, "membership.payment_after_expiry", makerspace=row.makerspace, target=row,
                     meta={"payment_id": payment.pk})
        return close_admission(None, row, "expired")
    try:
        with transaction.atomic():
            require_module(row.makerspace, "membership")
            from apps.makerspaces.membership_plan_promise import promise_holds
            policy = ensure_join_allowed(row.makerspace, plan=row.selected_plan,
                                         check_plan=not promise_holds(row, payment, now=now))
            return advance(None, row, policy, check_expiry=False)
    except (AdmissionError, AccountDeletionPending) as exc:
        if payment.status not in PAID_PAYMENT_STATUSES:
            raise
        row.refresh_from_db()
        audit.record(None, "membership.paid_admission_refused", makerspace=row.makerspace, target=row,
                     meta={"payment_id": payment.pk, "failure_type": type(exc).__name__})
        return close_admission(None, row, "canceled")


@transaction.atomic
def open_admission_refund(payment, *, actor=None):
    from apps.payments.models import RefundCase
    from apps.payments.services_refund_partial import add_due_share

    payment = Payment.objects.select_for_update().get(pk=payment.pk, makerspace_id=payment.makerspace_id)
    if payment.status not in PAID_PAYMENT_STATUSES or payment.refund_cases.filter(
        policy_snapshot__shares__contains=[{"reason_code": "membership_cancelled", "unfulfilled_admission": True}],
    ).exists():
        return None
    from apps.makerspaces.membership_plan_promise import time_known
    snapshot = {"unfulfilled_admission": True}
    if not time_known(payment):  # staff decide: it may have been paid before the deadline
        snapshot["payment_time_unknown"] = True
    case = add_due_share(payment, amount=payment.amount, reason_code=RefundCase.ReasonCode.MEMBERSHIP_CANCELLED,
                         actor=actor, snapshot=snapshot)
    notify_refund_due(payment)
    return case


def notify_refund_due(payment):
    """Tell the applicant, once per closed application, that their money is to come back."""
    from apps.makerspaces.membership_admission_notifications import notify_admission

    row = MembershipRequest.objects.filter(admission_payment=payment, makerspace_id=payment.makerspace_id).first()
    if row is not None and row.state in CLOSED_UNFULFILLED:
        notify_admission(row, "refund_due")


def _keep_for_payer(row, payment, now):
    """An unpaid application is not cancelled under a running debit, nor while staff are deciding an
    offline payment of it (their confirmation or rejection ends that), nor until a week after its time
    to pay is over, so that money committed in time can still be recorded (decision 2333)."""
    from apps.makerspaces.membership_plan_promise import payable_until
    from apps.payments import debits
    from apps.payments.checkout_coordination import settlement_in_progress

    if payment.status != Payment.Status.PENDING:
        return False
    if debits.pending(payment) or settlement_in_progress(payment):
        return True
    end = payable_until(row, payment)
    if now < end and row.expires_at < end:  # also gives applications open at the update the longer expiry
        row.expires_at = end
        row.save(update_fields=["expires_at"])
    return now < end + LATE_NEWS


def release_unadmittable(row, payment):
    """A charge on an application from before the joining rules can never admit: money taken gets a
    refund case, an unpaid charge is cancelled, and staff decide the application. Waits while money is
    still being decided. Caller holds the space and row locks."""
    from apps.makerspaces.membership_admission import transition
    from apps.payments import debits
    from apps.payments.checkout_coordination import settlement_in_progress
    from apps.payments.reconciliation import cancel_pending

    if payment.status == Payment.Status.PENDING:
        if debits.pending(payment) or settlement_in_progress(payment):
            return False
        payment = cancel_pending(makerspace=row.makerspace, subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST,
                                 subject_id=row.pk, actor=None)
    row.approved_at = row.approved_by = None
    row.save(update_fields=["approved_at", "approved_by"])
    transition(None, row, "requested")
    if payment is not None:
        open_admission_refund(payment)  # nothing unless money came in
    return True


def _release_stranded(*, limit, counts, failure_count):
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    stranded = rotation.turn(rbac.scope_for_scheduled_work(MembershipRequest.objects.all()).filter(
        admission_managed=False, state="awaiting_payment", admission_payment__isnull=False,
        makerspace_id__in=live_space_ids("membership"),
    ), "membership-admissions:stranded", limit)
    for row in bounded.page(stranded, "membership-admissions:stranded"):
        with fanout_tenant_write(row.makerspace_id, operation="membership_admission_release", counts=counts) as allowed:
            if not allowed:
                continue
            try:
                with transaction.atomic():
                    lock_makerspace(row.makerspace_id, role="write")
                    row = MembershipRequest.objects.select_for_update().get(pk=row.pk)
                    if row.state == "awaiting_payment" and not row.admission_managed:
                        payment = Payment.objects.select_for_update().get(
                            pk=row.admission_payment_id, makerspace_id=row.makerspace_id)
                        release_unadmittable(row, payment)
            except Exception:
                counts[failure_count] += 1
                logger.warning("membership_admission_release_failed", extra={"request_id": row.pk})


def refuse_while_payment_checked(actor, row):
    """Ending an application waits until its payment is decided (decision 2356)."""
    from apps.makerspaces.membership_charge_holds import refuse_while_money_under_way

    if row.admission_payment_id:
        refuse_while_money_under_way(actor, row.admission_payment)


def close_admission(actor, row, state="canceled", *, leaving=False):
    """Caller holds makerspace/request locks; a settled charge is never altered."""
    from apps.makerspaces.membership_admission import OPEN_STATES, transition
    from apps.payments.reconciliation import cancel_pending
    if row.state not in OPEN_STATES:
        raise AdmissionError("membership_request_terminal", gettext("This application is no longer open."))
    # Leaving never waits (decision 2367): the application closes, a charge with money on its way stays
    # pending, and a payment confirmed afterwards gets the refund case of a closed application.
    if not leaving:
        refuse_while_payment_checked(actor, row)
    transition(actor, row, state)
    if row.admission_payment_id:
        payment = cancel_pending(makerspace=row.makerspace, subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST,
                                 subject_id=row.pk, actor=actor)
        if payment is not None:
            open_admission_refund(payment, actor=actor)
    return row


def cancel_for_admitted_member(actor, membership):
    """Cancel unpaid admission dues after the locked revocation authorized the membership."""
    from apps.payments.reconciliation import cancel_pending

    rows = MembershipRequest.objects.filter(
        makerspace=membership.makerspace, user=membership.user, state="active",
        admission_managed=True, admission_payment__status=Payment.Status.PENDING,
    ).order_by("pk")
    # Revocation and all its charge cancellations commit together. This is not
    # scheduled discovery and must not inherit another member's sweep cursor.
    for row in rows:
        cancel_pending(makerspace=membership.makerspace,
                       subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST,
                       subject_id=row.pk, actor=actor)


def sweep_admissions(*, now=None, limit=200):
    from apps.makerspaces.membership_admission import OPEN_STATES
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    now = now or timezone.now()
    counts = {"expired": 0, "activated": 0, "failed": 0, "skipped": 0}
    from apps.makerspaces.scheduled_scope import live_space_ids
    scoped = rbac.scope_for_scheduled_work(MembershipRequest.objects.all()).filter(
        admission_managed=True, makerspace_id__in=live_space_ids("membership"),
    )
    # A held request waits for staff (or its hold expiry), so the expiry clock does not run on it (decision 975).
    # In turn: an application that cannot be closed stays due and must not hold back the others.
    rows = rotation.turn(scoped.filter(state__in=OPEN_STATES).exclude(state="held").filter(
        expires_at__lte=now), "membership-admissions:expiry", limit)
    # Cloud chunks checkpoint each pass independently after its row transaction.
    # Failed rows remain eligible on the next full cycle, after this page advances.
    failure_count = "skipped" if bounded.active() else "failed"
    for row in bounded.page(rows, "membership-admissions:expiry"):
        with fanout_tenant_write(row.makerspace_id, operation="membership_admission_expiry", counts=counts) as allowed:
            if not allowed:
                continue
            try:
                with transaction.atomic():
                    makerspace = lock_makerspace(row.makerspace_id, role="write")
                    from apps.makerspaces.platform import module_enabled
                    if not module_enabled(makerspace, "membership"):
                        counts["skipped"] += 1
                        continue
                    row = MembershipRequest.objects.select_for_update().get(pk=row.pk)
                    if row.state in OPEN_STATES and row.state != "held" and row.expires_at and row.expires_at <= now:
                        payment = Payment.objects.select_for_update().filter(
                            pk=row.admission_payment_id, makerspace_id=row.makerspace_id,
                        ).first()
                        if row.state == "awaiting_payment" and payment is not None and _keep_for_payer(row, payment, now):
                            counts["skipped"] += 1
                            continue
                        if row.state == "awaiting_payment" and payment is not None and payment.status in PAID_OR_WAIVED_PAYMENT_STATUSES:
                            _complete_paid_admission(row, payment, now=now)
                        else:
                            close_admission(None, row, "expired")
                        counts["expired"] += 1
            except Exception:
                counts[failure_count] += 1
                logger.warning("membership_admission_expiry_failed", extra={"request_id": row.pk})
    settled = rotation.turn(scoped.filter(
        Q(expires_at__gt=now) | Q(expires_at__isnull=True),
        state="awaiting_payment", admission_payment__status__in=PAID_OR_WAIVED_PAYMENT_STATUSES,
    ), "membership-admissions:settlement", limit)
    for row in bounded.page(settled, "membership-admissions:settlement"):
        with fanout_tenant_write(row.makerspace_id, operation="membership_admission_settlement", counts=counts) as allowed:
            if not allowed:
                continue
            try:
                result = resume_after_payment(row.admission_payment_id)
                counts["activated" if isinstance(result, MakerspaceMembership) else "skipped"] += 1
            except Exception:
                counts[failure_count] += 1
                logger.warning("membership_admission_activation_failed", extra={"request_id": row.pk})
    _release_stranded(limit=limit, counts=counts, failure_count=failure_count)
    try:
        from apps.makerspaces.membership_claim_reminders import cancel_left_behind, remind_undecided
        cancel_left_behind(limit=limit, counts=counts)
        remind_undecided(now=now, limit=limit, counts=counts)
    except Exception:  # noqa: BLE001 -- a reminder never hides the results above
        logger.exception("membership_claim_reminder_failed")
    try:
        from apps.makerspaces.membership_join_hold import sweep_join_order
        sweep_join_order(now=now, limit=limit, counts=counts)  # decision 975: hold expiry + form-due reminders
    except Exception:  # noqa: BLE001 -- the join-order pass never hides the expiry/settlement results above
        logger.exception("membership_join_order_sweep_failed")
    return counts
