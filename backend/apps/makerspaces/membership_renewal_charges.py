"""The sixth charge seam: record once, then attach a best-effort online rail."""
import logging

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts import rbac
from apps.accounts.account_obligations import AccountDeletionPending, lock_obligation_owner
from apps.audit import services as audit
from apps.makerspaces.guards import SurfaceOff
from apps.makerspaces.models import MembershipTerm

logger = logging.getLogger(__name__)


def raise_renewal(term):
    from apps.payments.availability import charge_tracking_enabled
    from apps.payments.models import Payment
    from apps.payments.services import create_payment
    from apps.payments.subjects import RENEWAL_SNAPSHOT_PREFIX

    try:
        with transaction.atomic():
            from apps.makerspaces.guards import require_module_locked
            from apps.makerspaces.models import MakerspaceMembership
            from apps.tenant_migration.gate_runtime import assert_write_allowed
            space_id = term.membership.makerspace_id
            assert_write_allowed(space_id)
            space = require_module_locked(space_id, "membership")
            membership = MakerspaceMembership.objects.select_for_update().get(pk=term.membership_id)
            locked = MembershipTerm.objects.select_for_update(of=("self",)).select_related("plan").get(pk=term.pk)
            locked.membership = membership
            membership.user = lock_obligation_owner(membership.user)
            if not membership.user.is_active:
                return "skipped"
            from apps.makerspaces.membership_plan_payment_mode import is_free
            from apps.makerspaces.membership_renewal_conditions import renewal_group_eligible, target_plan
            # The charge is for the NEXT term, so it prices and rails under the plan that term opens under.
            plan = target_plan(locked, timezone.now())
            from apps.makerspaces.membership_freeze import is_frozen
            if (is_frozen(membership) or membership.status != "active" or locked.status != "active"
                    or membership.renewal_cancelled_at or not locked.plan.is_active or not locked.plan.renews
                    or plan.renewal_price <= 0 or is_free(plan) or not charge_tracking_enabled(space, "membership")
                    or not renewal_group_eligible(membership, locked.plan)):
                return "skipped"
            if locked.renewal_covered_at or locked.renewal_credit_review_at:
                return "skipped"
            if locked.renewal_payment_id:
                term.renewal_payment = locked.renewal_payment
                return "skipped"
            lookup = dict(makerspace=space, subject_type=Payment.SubjectType.MEMBERSHIP_TERM,
                          subject_id=locked.pk)
            # A savepoint contains a uniqueness race; the outer transaction stays usable.
            try:
                with transaction.atomic():
                    if Payment.objects.filter(**lookup).exists():
                        raise IntegrityError("renewal charge already recorded")
                    # Decision 223 (k): approved volunteer hours reduce the renewal as a recorded credit.
                    from apps.makerspaces.membership_plan_types import term_days
                    from apps.makerspaces.volunteer_credit import reduce_charge, stamp_applied
                    amount, used = reduce_charge(space, membership.user, plan.renewal_price, plan.currency,
                                                 term_days=term_days(space, locked))
                    if amount <= 0:
                        # Volunteer credit covered the whole renewal: no debt, so no Payment (the ledger is
                        # append-only and payments are positive). A covered marker on the term tells the
                        # sweep it is already charged; the credits are stamped used with no payment.
                        stamp_applied(None, space, used, None, renewal=locked, currency=plan.currency)
                        now = timezone.now()
                        rbac.scope_for_scheduled_work(
                            MembershipTerm.objects.all(), makerspace_id=space.pk,
                            field="membership__makerspace_id",
                        ).filter(pk=term.pk).update(renewal_covered_at=now)
                        term.renewal_covered_at = now
                        audit.record(None, "membership.renewal_raised", makerspace=space, target=term,
                                     meta={"membership_id": term.membership_id, "term_id": term.pk,
                                           "payment_id": None, "covered_by_credit": True})
                        return "charged"
                    payment = create_payment(
                        **lookup, member=membership.user, amount=amount,
                        currency=plan.currency, created_by=membership.user,
                        subject_label=RENEWAL_SNAPSHOT_PREFIX + plan.name, due_at=locked.ends_at,
                    )
                    stamp_applied(None, space, used, payment)
            except IntegrityError:
                payment = rbac.scope_for_scheduled_work(
                    Payment.objects.all(), makerspace_id=space.pk,
                ).get(**lookup)
            rbac.scope_for_scheduled_work(
                MembershipTerm.objects.all(), makerspace_id=space.pk, field="membership__makerspace_id",
            ).filter(pk=term.pk).update(renewal_payment=payment)
            term.renewal_payment = payment
            audit.record(None, "membership.renewal_raised", makerspace=space, target=term,
                         meta={"membership_id": term.membership_id, "term_id": term.pk,
                               "payment_id": payment.pk})
        return "charged"
    except AccountDeletionPending:
        return "skipped"
    except SurfaceOff:
        # Decision 253(b): Membership off is by design, not a failure -- no retry state, no failed count.
        return "skipped"
    except Exception:
        logger.warning("membership_renewal_charge_failed", extra={"term_id": term.pk})
        return "failed"


def attempt_checkout(term_id, now):
    """Claim an attempt after the charge commits; observe the real provider outcome.

    Provider credentials/Payment have their own lock order. Release membership row
    locks before contacting the rail, and retain the surrounding tenant boundary.
    A crashed worker leaves a dated retry claim rather than duplicating the debt.
    """
    from datetime import timedelta
    from apps.makerspaces.guards import require_module_locked
    from apps.makerspaces.membership_renewals import automatic, grace_end, renewal_terms
    from apps.payments.availability import online_payments_enabled
    from apps.payments.models import Payment
    from apps.payments.services import create_checkout_url
    from apps.makerspaces.models import MakerspaceMembership

    with transaction.atomic():
        seed = renewal_terms().get(pk=term_id)
        space = require_module_locked(seed.membership.makerspace_id, "membership")
        member = rbac.scope_for_scheduled_work(
            MakerspaceMembership.objects.all(), makerspace_id=space.pk,
        ).select_for_update().get(pk=seed.membership_id)
        term = renewal_terms(space.pk).select_for_update().get(pk=term_id)
        term.membership = member
        auto = automatic(term)
        payment = term.renewal_payment
        if (member.status != "active" or member.renewal_cancelled_at or
            term.status != "active" or now >= grace_end(term) or not payment or
            payment.status != Payment.Status.PENDING or
            (auto and (term.renewal_retry_at is None or term.renewal_attempts > term.plan.renewal_retries or
                       (term.renewal_retry_at and term.renewal_retry_at > now)))):
            return
        from apps.makerspaces.membership_plan_payment_mode import rail_allowed
        from apps.makerspaces.membership_renewal_conditions import target_plan
        if not rail_allowed(target_plan(term, now)) or not online_payments_enabled(space, "membership"):
            # Cash-only debt is complete work, rather than a failing checkout job.
            term.renewal_retry_at = None
            term.save(update_fields=["renewal_retry_at"])
            return
        term.renewal_attempts += 1
        term.renewal_retry_at = now + timedelta(days=1) if auto and term.renewal_attempts <= term.plan.renewal_retries else None
        term.save(update_fields=["renewal_attempts", "renewal_retry_at"])
        attempt = term.renewal_attempts
        audit.record(None, "membership.renewal_checkout_attempted", makerspace=space,
                     target=term, meta={"attempt": attempt})
    failed = False
    try:
        create_checkout_url(payment.pk, actor=member.user)
    except Exception:
        failed = True
        logger.warning("membership_renewal_checkout_failed", extra={"term_id": term.pk})
    with transaction.atomic():
        require_module_locked(space.pk, "membership")
        rbac.scope_for_scheduled_work(
            MakerspaceMembership.objects.all(), makerspace_id=space.pk,
        ).select_for_update().get(pk=member.pk)
        term = renewal_terms(space.pk).select_for_update().get(pk=term_id)
        if term.renewal_attempts != attempt:
            return
        if not failed:
            term.renewal_retry_at = None
            term.save(update_fields=["renewal_retry_at"])
        else:
            from apps.makerspaces.membership_renewal_notifications import notify_term
            audit.record(None, "membership.renewal_retry", makerspace=space,
                         target=term, meta={"attempt": attempt})
            notify_term(term, "renewal_failed")
