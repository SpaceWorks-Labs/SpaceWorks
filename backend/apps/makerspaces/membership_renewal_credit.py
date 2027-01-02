"""Link and restore credit-only renewals, with a staff decision for incomplete evidence."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.audit import services as audit
from apps.makerspaces.community_policy import CommunityError
from apps.makerspaces.renewal_credit_evidence import (
    CANCELLED, MISSED, RenewalCreditEvidence, term_history,
)
from apps.makerspaces.volunteer_credit import restore_credit_rows
from apps.payments.money import exponent_ok


def _link(term, credits, actor):
    for credit, currency in credits.values():
        credit.applied_renewal_term_id = term.pk
        credit.applied_renewal_currency = currency
        credit.save(update_fields=["applied_renewal_term", "applied_renewal_currency"])
        audit.record(actor, "membership.volunteer_credit_renewal_linked",
                     makerspace=term.membership.makerspace, target=credit,
                     meta={"renewal_term_id": term.pk, "currency": currency}, using=term._state.db)


def _finish(term, credits, actor, *, recovered_cancellation=False):
    restored = restore_credit_rows(term.membership.makerspace, credits.values(), actor=actor, renewal=term)
    term.renewal_covered_at = None
    term.renewal_credit_review_at = None
    term.save(update_fields=["renewal_covered_at", "renewal_credit_review_at"])
    audit.record(actor, "membership.covered_renewal_cancelled", makerspace=term.membership.makerspace, target=term,
                 meta={"credit_recovery": recovered_cancellation}, using=term._state.db)
    return restored


def _hold(term, actor):
    term.renewal_credit_review_at = timezone.now()
    term.save(update_fields=["renewal_credit_review_at"])
    audit.record(actor, "membership.renewal_credit_review_opened", makerspace=term.membership.makerspace,
                 target=term, using=term._state.db)


def restore_covered_renewal(term, actor):
    """Cancel credit coverage while the term is locked. An opened review requires a decision."""
    if term.renewal_covered_at is None or term.renewal_credit_review_at:
        return
    evidence = RenewalCreditEvidence(term, lock=True)
    if not evidence.eligible:
        return
    credits = evidence.linked or evidence.recovered
    if not credits:
        _hold(term, actor)
        return
    _link(term, evidence.recovered, actor)
    _finish(term, credits, actor)


def review_candidates(term):
    return [
        {"id": row.pk, "amount": row.applied_amount, "currency": currency, "applied_at": row.applied_at}
        for row, currency in RenewalCreditEvidence(term).candidates.values()
    ]


def has_pending_review(membership):
    return membership.terms.filter(renewal_credit_review_at__isnull=False).exists()


def may_resolve_review(actor, space_id):
    return rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, space_id) and rbac.can(
        actor, rbac.Action.RECORD_PAYMENT, space_id,
    )


@transaction.atomic
def resolve_review(actor, term, *, credit_ids, currency):
    from apps.makerspaces.guards import require_module_locked
    from apps.makerspaces.member_unit_scope import require_member_in_scope
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    space_id = term.membership.makerspace_id
    assert_write_allowed(space_id)
    require_module_locked(space_id, "membership")
    rows = rbac.scope_by_action(
        actor, rbac.Action.MANAGE_MEMBERS, type(term).objects.all(), field="membership__makerspace_id",
    ).select_for_update(of=("self",)).select_related("membership__makerspace", "plan")
    term = get_object_or_404(rows, pk=term.pk, membership__makerspace_id=space_id)
    require_member_in_scope(actor, term.membership, rbac.Action.MANAGE_MEMBERS)
    if not may_resolve_review(actor, space_id):
        raise CommunityError(
            "renewal_credit_review_forbidden",
            gettext("Makerspace management and payment-recording access are required to resolve this review."),
        )
    evidence = RenewalCreditEvidence(term, lock=True) if term.renewal_credit_review_at else None
    if evidence is None or not evidence.eligible:
        raise CommunityError(
            "renewal_credit_review_not_pending", gettext("This cancellation no longer needs credit review."), 409,
        )

    candidates = evidence.candidates
    if any(credit_id not in candidates for credit_id in credit_ids):
        raise CommunityError(
            "renewal_credit_candidates_changed", gettext("The selected credits are no longer available for this review."), 409,
        )
    selected = [candidates[credit_id] for credit_id in credit_ids]
    if len({row.applied_at for row, _ in selected}) > 1:
        raise CommunityError(
            "renewal_credit_batch_mismatch", gettext("Select credits from a single application batch."), 409,
        )
    if any((known and known != currency) or not exponent_ok(row.applied_amount, currency) for row, known in selected):
        raise CommunityError(
            "renewal_credit_currency_mismatch", gettext("Use the currency recorded when these credits were applied."), 409,
        )

    credits = {row.pk: (row, currency) for row, _ in selected}
    _link(term, credits, actor)
    restored = _finish(term, credits, actor, recovered_cancellation=True)
    audit.record(actor, "membership.renewal_credit_review_resolved", makerspace=term.membership.makerspace, target=term,
                 meta={"credits_restored": restored, "currency": currency})
    return term


def backfill_term(term):
    """Called with the migration's historical models and the term row locked."""
    if term.renewal_credit_review_at:
        return
    history = term_history(term)
    previously_missed = (term.renewal_covered_at is None and history.filter(action=MISSED).exists()
                         and not history.filter(action=CANCELLED, meta__credit_recovery=True).exists())
    if term.renewal_covered_at is None and not previously_missed:
        return
    evidence = RenewalCreditEvidence(term, lock=True)
    if not evidence.eligible:
        return
    _link(term, evidence.recovered, None)
    is_cancelled = (previously_missed or term.status == "cancelled"
                    or term.membership.status == "revoked" or term.membership.renewal_cancelled_at is not None)
    if is_cancelled:
        credits = evidence.linked or evidence.recovered
        if credits:
            _finish(term, credits, None, recovered_cancellation=previously_missed)
        else:
            _hold(term, None)
