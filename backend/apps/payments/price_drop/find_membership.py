"""Paid membership fees for terms not yet started that would cost less now (#163A).

Two kinds of paid-but-unused term, both on the plan whose price was saved:

* an UPCOMING term (starts later) paid at admission, by renewal of the previous term,
  or by a staff-opened term charge -- its frozen `price` against the plan's price for
  that kind of term today;
* a RENEWAL already paid while the current term still runs, whose next term has not
  been opened yet -- the renewal amount charged against the plan's renewal price today.

The item is the charge (one charge buys one term), so a renewal paid early keeps its
history when its term opens. Only the dues are re-priced: a joining fee is not a plan
price. Approving one of these cases never ends the term (`approval.is_difference_case`).

Plan prices are entered prices, so both sides are compared on the charge's frozen entered
(pre-tax) figure and the difference is scaled by the tax actually charged on top of it
(1 for inclusive or untaxed charges).
"""

from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from apps.payments.price_drop.preview import note_other_currency
from apps.payments.models import Payment
from apps.payments.price_drop.shares import Affected, by_total
from apps.payments.constants import PAID_PAYMENT_STATUSES

MT = Payment.SubjectType.MEMBERSHIP_TERM
MR = Payment.SubjectType.MEMBERSHIP_REQUEST
MS = Payment.SubjectType.MEMBERSHIP_TERM_START


def _charge_for(term):
    if term.renewed_from_id:
        return MT, term.renewed_from_id
    if term.admission_request_id:
        return MR, term.admission_request_id
    return MS, term.pk


def _paid(makerspace, subject_type, subject_id):
    return (Payment.objects.filter(makerspace=makerspace, subject_type=subject_type, subject_id=subject_id,
                                   status__in=PAID_PAYMENT_STATUSES).prefetch_related("refund_cases").first())


def _entered(payment):
    """The price as entered that this charge was raised from; the amount when no tax was frozen."""
    value = (getattr(payment, "tax_snapshot", None) or {}).get("entered_amount")
    return Decimal(str(value)) if value not in (None, "") else payment.amount


def _credited(makerspace, payment):
    """Volunteer credit taken off this charge: part of the price, though not of the money."""
    from apps.makerspaces.models import VolunteerCredit

    used = VolunteerCredit.objects.filter(makerspace=makerspace, applied_payment=payment,
                                          status=VolunteerCredit.Status.USED)
    return used.aggregate(total=Sum("applied_amount"))["total"] or Decimal(0)


def _affected(plan, payment, before, after, starts_at, term_id):
    result = by_total(payment, f"membership_charge:{payment.pk}", before=before, after=after,
                      charged_for=_entered(payment))
    if result is None:
        return None
    baseline, owed = result
    return Affected(area="membership", item_type="membership_charge", item_id=payment.pk, label=plan.name,
                    payment=payment, before=baseline, after=Decimal(after), difference=owed, starts_at=starts_at,
                    timezone=plan.makerspace.timezone, facts={"plan_id": plan.pk, "term_id": term_id})


def find_membership(plan):
    from apps.makerspaces.membership_plan_types import price_for
    from apps.makerspaces.models import MembershipTerm

    makerspace, now, found = plan.makerspace, timezone.now(), []
    upcoming = MembershipTerm.objects.filter(plan=plan, status=MembershipTerm.Status.ACTIVE, starts_at__gt=now,
                                             price__isnull=False).order_by("starts_at", "pk")
    for term in upcoming:
        subject_type, subject_id = _charge_for(term)
        payment = _paid(makerspace, subject_type, subject_id)
        if payment is None:
            continue
        if payment.currency != plan.currency or payment.currency != (term.currency or payment.currency):
            note_other_currency(payment, "membership_charge", payment.pk, plan.name, payment.amount)
            continue
        row = _affected(plan, payment, term.price, price_for(plan, term.kind), term.starts_at, term.pk)
        if row is not None:
            found.append(row)
    running = MembershipTerm.objects.filter(plan=plan, status=MembershipTerm.Status.ACTIVE, starts_at__lte=now,
                                            ends_at__gt=now, next_term__isnull=True)
    for term in running.order_by("ends_at", "pk"):
        payment = _paid(makerspace, MT, term.pk)
        if payment is None:
            continue
        if payment.currency != plan.currency:
            note_other_currency(payment, "membership_charge", payment.pk, plan.name, payment.amount)
            continue
        before = _entered(payment) + _credited(makerspace, payment)
        row = _affected(plan, payment, before, plan.renewal_price, term.ends_at, None)
        if row is not None:
            found.append(row)
    return found
