"""Decision 223 (k), lane L3b: approved volunteer hours become a recorded membership credit.

Conversion. The policy says "N hours earn a discount amount (or free days)". `convert_available_minutes`
turns approved minutes that no credit has consumed yet into whole credits of `volunteer_minutes_per_credit`
each; the remainder keeps waiting. It runs under the member's row lock so two approvals cannot mint the same
credit twice.

Application (the membership charge path). `reduce_charge` is called by the two seams that raise a membership
term charge (`membership_term_charges`, `membership_renewal_charges`) BEFORE they record the debt. It
returns the net amount to record; each credit it uses is stamped with the payment afterwards by
`stamp_applied`. A credit is therefore a visible, audited ledger row (who, how many hours, how much, which
charge), never a silent price change, and it works with the payments rail off. A credit larger than the
charge is split: the used part is stamped, the remainder stays available.

Free days are applied as a prorated reduction (`days / term length` of the term price), the cleanest way to
express "free days" without moving a term's dates (auto decision).
"""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.translation import gettext

from apps.core.lock_order import lock_related_makerspaces, lock_makerspaces
from apps.audit import services as audit
from apps.hardware_requests.workflow_errors import InvalidTransition
from apps.makerspaces.community_policy import policy_for, volunteer_on
from apps.makerspaces.models import VolunteerCredit, VolunteerHourEntry
from apps.payments.money import quantize_money


# Owner decision O3: one call mints at most this many credit rows; the rest wait for the next conversion.
MAX_CREDITS_PER_CALL = 100


def _consumed_minutes(makerspace, member):
    # A VOID credit still consumed its minutes: excluding it re-minted the voided credit on the
    # next conversion, which made "void" a no-op (final audit 0.12.0).
    return VolunteerCredit.objects.filter(makerspace=makerspace, member=member).aggregate(
        total=Sum("minutes_converted"))["total"] or 0


def convert_available_minutes(actor, makerspace, member, currency=""):
    """Mint credits for whole blocks of approved, unconverted minutes. Returns the new credits."""
    policy = policy_for(makerspace)
    block = policy.volunteer_minutes_per_credit
    value = policy.volunteer_credit_amount if policy.volunteer_credit_kind == "discount" else policy.volunteer_credit_days
    if not volunteer_on(makerspace) or block <= 0 or not value:
        return []
    created = []
    if not currency and policy.volunteer_credit_kind == "discount":
        # m22: a currency-less discount would apply to a charge in any currency; pin it to the space default.
        from apps.payments.models import MakerspacePaymentSettings
        currency = MakerspacePaymentSettings.for_makerspace(makerspace).default_currency
    with transaction.atomic():
        from apps.accounts.models import User
        lock_makerspaces((makerspace.pk,), role="write")
        User.objects.select_for_update().get(pk=member.pk)
        approved = VolunteerHourEntry.objects.filter(
            makerspace=makerspace, member=member, status=VolunteerHourEntry.Status.APPROVED,
        ).aggregate(total=Sum("minutes"))["total"] or 0
        blocks = (approved - _consumed_minutes(makerspace, member)) // block
        for _ in range(max(0, min(blocks, MAX_CREDITS_PER_CALL))):
            credit = VolunteerCredit.objects.create(
                makerspace=makerspace, member=member, minutes_converted=block, kind=policy.volunteer_credit_kind,
                amount=policy.volunteer_credit_amount if policy.volunteer_credit_kind == "discount" else 0,
                days=policy.volunteer_credit_days if policy.volunteer_credit_kind == "free_days" else 0,
                currency=(currency or "").lower(), created_by=actor)
            audit.record(actor, "membership.volunteer_credit_created", makerspace=makerspace, target=credit,
                         meta={"minutes": block, "kind": credit.kind})
            created.append(credit)
    return created


def available_credits(makerspace, member):
    return VolunteerCredit.objects.filter(
        makerspace=makerspace, member=member, status=VolunteerCredit.Status.AVAILABLE)


def reduce_charge(makerspace, member, gross, currency, *, term_days, floor=Decimal("0")):
    """`(net_amount, used)` for one membership charge. `used` is a list of `(credit_id, applied_amount)`.

    Call inside the caller's transaction, before `create_payment`. With the capability off, no credits, or a
    non-positive gross, the charge is returned unchanged.
    """
    gross = Decimal(gross)
    if not volunteer_on(makerspace) or gross <= 0:
        return gross, []
    remaining, used = gross, []
    gross_floor = Decimal(floor)
    daily = quantize_money(gross / Decimal(max(1, term_days)), currency, ROUND_HALF_UP)
    for credit in available_credits(makerspace, member).select_for_update().order_by("created_at", "pk"):
        if remaining <= gross_floor:
            break
        if credit.currency and credit.currency != (currency or "").lower():
            continue
        if credit.kind == "discount":
            worth = Decimal(credit.amount)
        else:
            worth = quantize_money(daily * credit.days, currency, ROUND_HALF_UP)
        take = min(worth, remaining - gross_floor)
        if take <= 0:
            continue
        if take < worth:
            _split(credit, worth - take, currency)
        used.append((credit.pk, take))
        remaining -= take
    return quantize_money(remaining, currency), used


def _split(credit, left_value, currency):
    """Leave the unused part of a credit available as a new row; the original is stamped when applied.

    Free days left over are carried as their money value in the charge's currency: turning them back into whole
    days had to round, which either gave value away or took it from the member.
    """
    VolunteerCredit.objects.create(
        makerspace=credit.makerspace, member=credit.member, minutes_converted=0, kind="discount",
        amount=left_value, days=0,
        currency=credit.currency if credit.kind == "discount" else (currency or "").lower(),
        split_from=credit, created_by=credit.created_by)


def stamp_applied(actor, makerspace, used, payment, *, renewal=None, currency=""):
    """Record on each used credit the charge it reduced, and audit it. `used` comes from `reduce_charge`.

    Only an ``available`` credit can be applied: a used or void one is history, so stamping it again would
    overwrite the charge it really reduced. Every credit is locked and checked before the first write, so a
    refusal (typed 409 ``invalid_transition``) leaves the whole batch untouched.
    """
    ids = [credit_id for credit_id, _amount in used]
    locked = {row.pk: row for row in VolunteerCredit.objects.select_for_update().filter(makerspace=makerspace, pk__in=ids)}
    if any(credit_id not in locked or locked[credit_id].status != VolunteerCredit.Status.AVAILABLE
           for credit_id in ids):
        raise InvalidTransition(gettext("Only an available volunteer credit can be applied to a charge."))
    now = timezone.now()
    for credit_id, amount in used:
        credit = locked[credit_id]
        credit.status, credit.applied_payment, credit.applied_amount, credit.applied_at = (
            VolunteerCredit.Status.USED, payment, amount, now)
        credit.applied_renewal_term = renewal
        credit.applied_renewal_currency = currency if renewal is not None else ""
        credit.save(update_fields=["status", "applied_payment", "applied_amount", "applied_at",
                                   "applied_renewal_term", "applied_renewal_currency"])
        audit.record(actor, "membership.volunteer_credit_applied", makerspace=makerspace, target=credit,
                     meta={"payment_id": getattr(payment, "pk", None), "applied_amount": str(amount),
                           "renewal_term_id": getattr(renewal, "pk", None), "currency": currency or getattr(payment, "currency", "")})


def restore_applied(makerspace, *, actor, payment):
    """Restore the credits attached to a cancelled payment while their rows are locked."""
    credits = list(VolunteerCredit.objects.select_for_update().filter(
        makerspace=makerspace, status=VolunteerCredit.Status.USED, applied_payment=payment,
    ).order_by("pk"))
    restore_credit_rows(makerspace, ((credit, payment.currency) for credit in credits), actor=actor, payment=payment)
    return bool(credits)


def restore_credit_rows(makerspace, credits, *, actor, payment=None, renewal=None):
    """Append replacements for locked credit rows using the currency of their application."""
    restored = 0
    for credit, currency in credits:
        using = credit._state.db
        History = credit._meta.apps.get_model("audit", "AuditLog")
        if History.objects.using(using).filter(
            makerspace=makerspace, target_type="makerspaces.volunteercredit", target_id=str(credit.pk),
            action="membership.volunteer_credit_restored",
        ).exists():
            continue
        replacement = type(credit).objects.using(using).create(
            makerspace=makerspace, member_id=credit.member_id, minutes_converted=0, kind="discount",
            amount=credit.applied_amount, days=0, currency=currency,
            split_from=credit, created_by_id=getattr(actor, "pk", None),
        )
        audit.record(actor, "membership.volunteer_credit_restored", makerspace=makerspace, target=credit,
                     meta={"replacement_id": replacement.pk, "amount": str(replacement.amount),
                           "currency": replacement.currency, "payment_id": getattr(payment, "pk", None),
                           "renewal_term_id": getattr(renewal, "pk", None)}, using=using)
        restored += 1
    return restored


def void_credit(actor, credit, reason):
    with transaction.atomic():
        row = lock_related_makerspaces(
            VolunteerCredit.objects.select_related('makerspace')
            .filter(pk=credit.pk), role="write",
        ).select_for_update(of=('self',)).get()
        if row.status == VolunteerCredit.Status.AVAILABLE:
            row.status, row.void_reason = VolunteerCredit.Status.VOID, (reason or "").strip()[:200]
            row.save(update_fields=["status", "void_reason"])
            audit.record(actor, "membership.volunteer_credit_voided", makerspace=row.makerspace, target=row)
    return row
