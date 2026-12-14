"""Recover a credit-only renewal from the order and contents of its ledger events.

The legacy writer stamped all credits of one charge with the same instant, audited each
credit, set the coverage marker, then audited the charge, under the membership lock.
Use those boundaries and the values actually applied. The current plan price, currency
and configuration can all have changed since the charge.
"""
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.db.models import CharField
from django.db.models.functions import Cast

from apps.payments.money import exponent_ok

CREDIT_TARGET = "makerspaces.volunteercredit"
TERM_TARGET = "makerspaces.membershipterm"
APPLIED = "membership.volunteer_credit_applied"
RESTORED = "membership.volunteer_credit_restored"
RAISED = "membership.renewal_raised"
MISSED = "membership.volunteer_credit_restore_unlinked"
CANCELLED = "membership.covered_renewal_cancelled"


def _rows(term, app, model):
    return term._meta.apps.get_model(app, model).objects.using(term._state.db)


def term_history(term):
    return _rows(term, "audit", "AuditLog").filter(
        makerspace_id=term.membership.makerspace_id, target_type=TERM_TARGET, target_id=str(term.pk),
    )


def scoped_terms(term):
    return _rows(term, "makerspaces", "MembershipTerm").filter(
        membership__makerspace_id=term.membership.makerspace_id,
        membership__user_id=term.membership.user_id,
    )


def credit_only(term):
    if term.renewal_payment_id or scoped_terms(term).filter(renewed_from_id=term.pk).exists():
        return False
    # A receipt can only settle a Payment. Exclude ledger-backed renewals even if the
    # term's pointer was lost, and exclude credit applications whose audit names a Payment.
    return not _rows(term, "payments", "Payment").filter(
        makerspace_id=term.membership.makerspace_id, subject_type="membership_term", subject_id=term.pk,
    ).exists()


def _currency(value):
    return value.lower() if isinstance(value, str) and re.fullmatch(r"[a-zA-Z]{3}", value) else ""


def _same_amount(event, credit):
    try:
        return Decimal(str(event.meta.get("applied_amount"))) == credit.applied_amount
    except InvalidOperation:
        return False


class RenewalCreditEvidence:
    def __init__(self, term, *, lock=False):
        self.term = term
        self.linked = {}
        self.candidates = {}
        self.recovered = {}
        self.eligible = credit_only(term)
        if not self.eligible:
            return

        credits = _rows(term, "makerspaces", "VolunteerCredit").filter(
            makerspace_id=term.membership.makerspace_id, member_id=term.membership.user_id,
            status="used", applied_payment__isnull=True, applied_amount__gt=0,
        )
        if lock:
            credits = credits.select_for_update()
        direct = {
            row.pk: (row, _currency(row.applied_renewal_currency or row.currency))
            for row in credits.filter(applied_renewal_term_id=term.pk).order_by("pk")
        }
        if direct:
            if all(currency and exponent_ok(row.applied_amount, currency) for row, currency in direct.values()):
                self.linked = direct
            else:
                self.candidates = direct
            return

        history = term_history(term)
        previous_miss = history.filter(action=MISSED).order_by("-created_at", "-pk").first()
        coverage_at = term.renewal_covered_at
        cutoff = coverage_at or (previous_miss.created_at if previous_miss else None)
        if cutoff is None:
            return

        related = scoped_terms(term).annotate(audit_id=Cast("pk", CharField())).values("audit_id")
        events = _rows(term, "audit", "AuditLog").filter(
            makerspace_id=term.membership.makerspace_id, target_type=TERM_TARGET, target_id__in=related,
            action__in=(RAISED, "membership.term_charge_raised"),
            meta__covered_by_credit=True, meta__payment_id__isnull=False, meta__payment_id=None,
        )
        confirmations = events.filter(action=RAISED, actor_id__isnull=True, target_id=str(term.pk))
        if coverage_at is not None:
            confirmation = confirmations.filter(created_at__gte=coverage_at).order_by("created_at", "pk").first()
        else:
            confirmation = confirmations.filter(created_at__lt=cutoff).order_by("-created_at", "-pk").first()
        if coverage_at is None and confirmation:
            cutoff = confirmation.created_at
        # Another credit-only charge for this member closes its application batch.
        previous = (events.filter(created_at__lt=cutoff).order_by("-created_at", "-pk").first()
                    if coverage_at is not None or confirmation else None)

        credits = credits.filter(
            applied_renewal_term__isnull=True, applied_at__gte=term.created_at, applied_at__lte=cutoff,
        )
        if previous:
            credits = credits.filter(applied_at__gt=previous.created_at)
        rows = list(credits.order_by("pk"))
        applications = defaultdict(list)
        restored = set()
        for event in _rows(term, "audit", "AuditLog").filter(
            makerspace_id=term.membership.makerspace_id, target_type=CREDIT_TARGET,
            target_id__in=[str(row.pk) for row in rows], action__in=(APPLIED, RESTORED),
        ):
            if event.action == APPLIED:
                applications[event.target_id].append(event)
            else:
                restored.add(event.target_id)

        explicit, original = {}, set()
        for row in rows:
            key = str(row.pk)
            if key in restored:
                continue
            history = applications[key]
            if any(event.meta.get("payment_id") is not None for event in history):
                continue
            renewal_links = {event.meta["renewal_term_id"] for event in history
                             if isinstance(event.meta.get("renewal_term_id"), int)}
            if renewal_links - {term.pk}:
                continue
            proof = [event for event in history if _same_amount(event, row)
                     and row.applied_at <= event.created_at <= cutoff and "payment_id" in event.meta]
            currency = _currency(row.currency)
            if len(proof) == 1:
                event = proof[0]
                recorded_currency = _currency(event.meta.get("currency"))
                if currency and recorded_currency and recorded_currency != currency:
                    currency = ""
                else:
                    currency = recorded_currency or currency
                    if event.actor_id is None and len(history) == 1:
                        original.add(row.pk)
                    if event.meta.get("renewal_term_id") == term.pk and currency and exponent_ok(row.applied_amount, currency):
                        explicit[row.pk] = (row, currency)
            self.candidates[row.pk] = (row, currency)

        explicit_stamps = {row.applied_at for row, _ in explicit.values()}
        explicit_batch = {row.pk for row in rows if row.applied_at in explicit_stamps}
        if len(explicit_stamps) == 1 and explicit_batch == explicit.keys():
            self.recovered = explicit
        elif confirmation and rows and len(rows) == len(original):
            self.recovered = self._confirmed_batch(rows, confirmation)

    def _confirmed_batch(self, rows, confirmation):
        if len({row.applied_at for row in rows}) != 1:
            return {}
        # Incomplete history for a different renewal in the same interval prevents
        # treating the only visible application batch as proof of ownership.
        other = scoped_terms(self.term).exclude(pk=self.term.pk).filter(
            renewal_covered_at__gte=rows[0].applied_at, renewal_covered_at__lte=confirmation.created_at,
        )
        if other.exists():
            return {}
        currencies = {code for _, code in self.candidates.values() if code}
        frozen = _currency(confirmation.meta.get("currency"))
        if frozen:
            currencies.add(frozen)
        if len(currencies) != 1:
            return {}
        currency = currencies.pop()
        if any(not exponent_ok(row.applied_amount, currency) for row in rows):
            return {}
        return {row.pk: (row, currency) for row in rows}
