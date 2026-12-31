"""Locked, idempotent renewal automation; lapse never revokes membership authority."""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import CharField, Exists, F, OuterRef, Q
from django.db.models.functions import Cast
from django.utils import timezone

from apps.accounts import rbac
from apps.accounts.account_obligations import AccountDeletionPending, lock_obligation_owner
from apps.audit import services as audit
from apps.makerspaces.local_time import to_local
from apps.makerspaces.models import MakerspaceMembership, MembershipTerm
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.makerspaces.membership_renewal_charges import raise_renewal, attempt_checkout
from apps.operations.cloud_jobs import bounded
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES
from apps.payments.models import Payment, PaymentCaptureFlag, RefundCase
from apps.payments.refund_case_money import about

logger = logging.getLogger(__name__)


def _money_goes_back():
    """The renewal's money is owed back. A price drop gives only the difference back, and a second payment is
    about other money, so neither counts. Money that arrived for a cancelled renewal goes back until staff keep
    it: they decline its case, or issue the receipt when there is no case."""
    left = RefundCase.objects.filter(about("membership_cancelled"), payment=OuterRef("renewal_payment"),
                                     status__in=("open", "approval_failed", "approved", "void"))
    late = PaymentCaptureFlag.objects.filter(
        payment=OuterRef("renewal_payment"), kind="late", prior_status=Payment.Status.CANCELED,
    ).exclude(refund_case__status="declined").exclude(refund_case__isnull=True, resolution="issue_received")
    return Exists(left) | Exists(late)


def owed_back():
    """Money recorded after the member left opens no term if they return (B05-r13)."""
    return Q(status="expired") & _money_goes_back()


def _goes_back_now(term):
    """Asked again under the lock that a late payment and every refund decision take: the renewal money
    either opens the next term or goes back, never both."""
    if term.renewal_payment_id is None:
        return False
    space_id = term.membership.makerspace_id
    Payment.objects.select_for_update().get(pk=term.renewal_payment_id, makerspace_id=space_id)
    return renewal_terms(space_id).filter(_money_goes_back(), pk=term.pk).exists()


def renewal_terms(makerspace_id=None):
    """The internal tenant boundary for both discovery and locked renewal reads."""
    return rbac.scope_for_scheduled_work(
        MembershipTerm.objects.all(), makerspace_id=makerspace_id,
        field="membership__makerspace_id",
    )


def renewal_prepaid(term):
    """The next term is already paid (or covered by credit): decision 1128 honours it even if the plan was deactivated."""
    paid = term.renewal_payment
    return bool(term.renewal_covered_at) or bool(paid and paid.status in PAID_OR_WAIVED_PAYMENT_STATUSES)


def automatic(term):
    return (term.renewal_credit_review_at is None and term.plan.auto_renew and
            (term.plan.is_active or renewal_prepaid(term)) and
            term.membership.renewal_cancelled_at is None and
            term.membership.status == "active" and
            feature_enabled(term.membership.makerspace, "membership.auto_renew"))


def grace_end(term):
    if term.grace_until:
        return term.grace_until
    if not automatic(term):
        return term.ends_at
    return to_local(term.membership.makerspace, term.ends_at) + timedelta(days=term.plan.effective_grace_days)


def current_terms(membership, *, now=None):
    """Actual coverage, including snapshotted grace; a future prepaid term isn't current."""
    now = now or timezone.now()
    terms = MembershipTerm.objects.filter(membership=membership, status="active", starts_at__lte=now)
    terms = rbac.scope_by_makerspace(membership.user, terms, "membership__makerspace_id")
    return [term for term in terms.select_related("plan", "membership__makerspace")
            if grace_end(term) > now]


def _expire(term):
    if term.status != MembershipTerm.Status.ACTIVE:
        return
    term.status = MembershipTerm.Status.EXPIRED
    term.save(update_fields=["status"])
    audit.record(None, "membership.term_expired", makerspace=term.membership.makerspace,
                 target=term, meta={"membership_id": term.membership_id, "term_id": term.pk})
    from apps.makerspaces.membership_term_history import record_expiry
    record_expiry(term)


def _open_next(term, now=None):
    from apps.makerspaces.membership_plan_services import create_term
    from apps.makerspaces.membership_plan_types import late_renewal_start
    rows = renewal_terms(term.membership.makerspace_id)
    if not term.plan.renews or rows.filter(renewed_from=term).exists():
        return False
    # Staff may already have opened the successor. Never duplicate it or change plan.
    if rows.filter(membership=term.membership, status="active", starts_at__gte=term.ends_at).exists():
        return False
    if _goes_back_now(term):
        return False
    from apps.makerspaces import membership_renewal_conditions as conditions
    now = now or timezone.now()
    if not conditions.renewal_group_eligible(term.membership, term.plan):
        return False
    reason = conditions.hold_reason(term)
    if reason is not None:
        conditions.mark_held(term, reason, now)
        return False
    plan = conditions.target_plan(term, now)
    paid = term.renewal_payment
    starts_at = late_renewal_start(term.plan, term, now)
    next_term = create_term(None, term.membership, plan, starts_at=starts_at, renewed_from=term,
                            price=paid.amount if paid is not None and paid.status != "waived"
                            else (0 if paid is None and term.renewal_covered_at else None))
    from apps.makerspaces.membership_renewal_notifications import notify_term
    notify_term(next_term, "renewed")
    audit.record(None, "membership.renewed", makerspace=term.membership.makerspace,
                 target=term, meta={"membership_id": term.membership_id, "term_id": next_term.pk})
    if plan.pk != term.plan_id:
        audit.record(None, "membership.renewed_into_plan", makerspace=term.membership.makerspace, target=term,
                     meta={"membership_id": term.membership_id, "term_id": next_term.pk,
                           "from_plan_id": term.plan_id, "to_plan_id": plan.pk})
    return True


def _process(term_id, now, counts):
    from apps.makerspaces.guards import require_module_locked
    from apps.payments.availability import charge_tracking_enabled

    with transaction.atomic():
        seed = renewal_terms().get(pk=term_id)
        from apps.tenant_migration.gate_runtime import assert_write_allowed
        assert_write_allowed(seed.membership.makerspace_id)
        require_module_locked(seed.membership.makerspace_id, "membership")
        membership = rbac.scope_for_scheduled_work(
            MakerspaceMembership.objects.all(), makerspace_id=seed.membership.makerspace_id,
        ).select_for_update().get(pk=seed.membership_id)
        term = renewal_terms(membership.makerspace_id).select_for_update().get(pk=term_id)
        membership.user = lock_obligation_owner(membership.user)
        if not membership.user.is_active:
            counts["skipped"] += 1
            return
        term.membership = membership
        auto = automatic(term)
        if membership.status != "active" or term.status == "cancelled":
            return
        from apps.makerspaces.membership_freeze import is_frozen
        if is_frozen(membership):
            # Decision 980: a paused membership neither renews, expires nor raises a charge; the term's end
            # moves on resume, so there is nothing to decide until then.
            counts["skipped"] += 1
            return
        days_left = (to_local(membership.makerspace, term.ends_at).date() - to_local(membership.makerspace, now).date()).days
        window = term.plan.renewal_open_days if auto else 7
        if auto and term.grace_until is None:
            term.grace_until = grace_end(term)
            term.save(update_fields=["grace_until"])
            audit.record(None, "membership.grace_promised", makerspace=membership.makerspace,
                         target=term)
        if (term.renewal_credit_review_at is None and membership.renewal_cancelled_at is None
                and (term.plan.is_active or renewal_prepaid(term))
                and term.plan.renews and days_left <= window):
            paid = bool(term.renewal_covered_at) or (term.renewal_payment and term.renewal_payment.status in PAID_OR_WAIVED_PAYMENT_STATUSES)
            from apps.makerspaces.membership_plan_payment_mode import is_free
            from apps.makerspaces.membership_renewal_conditions import target_plan
            target = target_plan(term, now)
            # Decision 1139: a PREPAID renewal opens whatever the plan's auto_renew flag and the
            # `membership.auto_renew` switch say; those govern only whether new charges are raised.
            if paid or (auto and (target.renewal_price <= 0 or is_free(target)
                                  or not charge_tracking_enabled(membership.makerspace, "membership"))):
                if _open_next(term, now):
                    counts["opened"] += 1
            # Decision 1148 (extended): auto-renew off (plan flag or switch) raises NO new renewal charge;
            # the member or staff renews through the manual flows.
            elif (auto and term.status == "active" and now < grace_end(term) and
                  term.renewal_payment_id is None and term.renewal_covered_at is None and
                  term.renewal_attempts <= term.plan.renewal_retries and
                  (term.renewal_retry_at is None or term.renewal_retry_at <= now)):
                result = raise_renewal(term)
                counts[result] += 1
                if result == "failed" and auto:
                    _retry_state(term, now)
                elif result == "charged":
                    if auto:
                        # Commit the initial attempt identity too; a worker death
                        # between commit and the callback is recoverable by F1.
                        term.renewal_retry_at = now
                        term.save(update_fields=["renewal_retry_at"])
                    transaction.on_commit(lambda: attempt_checkout(term.pk, now))
            elif auto and now < grace_end(term) and term.renewal_retry_at and term.renewal_retry_at <= now:
                counts["retried"] += 1  # it asks the payment provider, so it is work the limit counts
                transaction.on_commit(lambda: attempt_checkout(term.pk, now))
        if term.status == "active" and now >= grace_end(term):
            _expire(term)
            counts["expired"] += 1


def _retry_state(term, now):
    from apps.makerspaces.membership_renewal_notifications import notify_term
    term.renewal_attempts += 1
    term.renewal_retry_at = (now + timedelta(days=1) if term.renewal_attempts <= term.plan.renewal_retries else None)
    term.save(update_fields=["renewal_attempts", "renewal_retry_at"])
    audit.record(None, "membership.renewal_retry", makerspace=term.membership.makerspace,
                 target=term, meta={"attempt": term.renewal_attempts})
    notify_term(term, "renewal_failed")


def _run_one(term_id, now, counts):
    try:
        _process(term_id, now, counts)
    except AccountDeletionPending:
        counts["skipped"] += 1
        _record_renewal_backoff(term_id, now)
    except Exception:
        counts["failed"] += 1
        logger.exception("membership_renewal_failed", extra={"term_id": term_id})
        _record_renewal_backoff(term_id, now)


def _record_renewal_backoff(term_id, now):
    term = renewal_terms().select_related("membership__makerspace").filter(pk=term_id).first()
    if term is not None:
        audit.record(None, "membership.renewal_processing_deferred", makerspace=term.membership.makerspace,
                     target=term, meta={"attempted_at": now.isoformat(), "retry_at": (now + timedelta(hours=6)).isoformat()})


def run_membership_renewals(*, now=None, limit=200, makerspace_id=None):
    from apps.tenant_migration.gate_runtime import _boundary_shared_locks, fanout_tenant_write
    now = now or timezone.now()
    counts = {key: 0 for key in ("expired", "charged", "skipped", "failed", "opened", "retried")}
    # Read via RBAC's internal tenant boundary, including expired-in-grace candidates.
    rows = rbac.scope_for_scheduled_work(
        MembershipTerm.objects.filter(membership__status="active").filter(
            Q(status="active") | Q(status="expired", next_term__isnull=True, renewal_credit_review_at__isnull=True,
                                   membership__renewal_cancelled_at__isnull=True,
                                   renewal_payment__status__in=PAID_OR_WAIVED_PAYMENT_STATUSES) |
            Q(status="expired", next_term__isnull=True, renewal_credit_review_at__isnull=True,
              membership__renewal_cancelled_at__isnull=True, renewal_covered_at__isnull=False),
        ), makerspace_id=makerspace_id, field="membership__makerspace_id",
    ).filter(Q(ends_at__lte=now + timedelta(days=8)) |
             Q(plan__auto_renew=True, ends_at__lte=now + timedelta(days=1) + F("plan__renewal_open_days") * timedelta(days=1)))
    successors = renewal_terms(makerspace_id).filter(membership_id=OuterRef("membership_id"),
        status="active", starts_at__gte=OuterRef("ends_at")).exclude(pk=OuterRef("pk"))
    rows = rows.annotate(staff_successor=Exists(successors)).filter(
        # A paid predecessor with a successor needs only its eventual expiry.
        # Keeping it in the bounded queue throughout grace starves other members.
        Q(staff_successor=False, next_term__isnull=True, renewal_credit_review_at__isnull=True)
        | Q(status="active", grace_until__lte=now)
        | Q(status="active", grace_until__isnull=True, ends_at__lte=now),
    ).select_related("membership__makerspace").order_by("ends_at", "pk")
    # A paused membership is decided on resume (its term end moves), so its terms leave the bounded queue instead of
    # being re-skipped every hour: 200 overdue frozen rows would otherwise starve everyone else (REVIEW-984).
    from apps.makerspaces.membership_freeze import FEATURE as FREEZE_FEATURE
    from apps.makerspaces.models_membership_freeze import MembershipFreeze
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.audit.models import AuditLog

    backoff = AuditLog.objects.filter(
        makerspace_id=OuterRef("membership__makerspace_id"), target_type="makerspaces.membershipterm",
        target_id=Cast(OuterRef("pk"), CharField()), action="membership.renewal_processing_deferred",
        created_at__gt=timezone.now() - timedelta(hours=6),
    )
    rows = rows.filter(membership__makerspace_id__in=live_space_ids("membership")).exclude(Exists(backoff)).exclude(owed_back())
    rows = rows.exclude(Q(status="active", ends_at__gt=now, renewal_payment__isnull=True) & (  # waits for its retry
        Q(renewal_retry_at__gt=now) | Q(renewal_attempts__gt=F("plan__renewal_retries"))
    ))
    paused = MembershipFreeze.objects.filter(membership_id=OuterRef("membership_id"), status="active")
    live_freeze_spaces = live_space_ids(FREEZE_FEATURE)
    if live_freeze_spaces:
        rows = rows.exclude(Exists(paused), membership__makerspace_id__in=live_freeze_spaces)
    closed = set()  # Soonest first. The limit counts terms acted on: one that waits, or of a closed space, blocks nobody.
    for term in bounded.page(rows, "membership-renewals"):
        if sum(counts.values()) - counts["skipped"] >= limit:
            break
        space = term.membership.makerspace
        if space.pk in closed or not module_enabled(space, "membership"):
            counts["skipped"] += 1
            continue
        # F1 already owns a dedicated boundary; a second one behind a queued writer would deadlock with that writer.
        if space.pk in _boundary_shared_locks.get():
            _run_one(term.pk, now, counts)
            continue
        closed.add(space.pk)  # until its gate lets this run in
        with fanout_tenant_write(space.pk, operation="membership_renewal", counts=counts) as permitted:
            if permitted:
                closed.discard(space.pk)
                _run_one(term.pk, now, counts)
    return counts
