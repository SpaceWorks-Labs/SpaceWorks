"""What a cancellation entitles a member to get back. Pure arithmetic over one charge.

Computing a figure is all this does: it never opens a case, writes a row or moves
money. The order is fixed so two staff screens can never disagree:

1. the refundable balance (amount minus counted refunds and lost disputes) caps everything;
2. a space-cancelled event is owed in full (owner decision 60), and so is an event place staff took
   away while no policy is set (decision 2396);
3. otherwise the area's `RefundPolicy` picks a band -- for events and bookings from how
   long before the start the cancellation happened, for a membership term from how far
   into the term it was (`refund_policy_membership`, decision 68) -- then keeps the fee;
4. money already refunded outside a case is subtracted (R7); a price drop instead lowers the cost the
   policy is applied to and is not taken off again (decision 2377);
5. the result is floored at zero and rounded DOWN to the stored precision, so a policy
   can never owe a fraction of a minor unit more than the space agreed to.

Amounts are stored to three decimal places. The currency's exponent determines
whether a refund rounds down to whole units, hundredths or thousandths.
"""

from decimal import ROUND_DOWN, Decimal

from hashlib import sha256
from django.db.models import Q, Sum
from django.utils import timezone

from apps.payments.availability import SUBJECT_DOMAINS
from apps.payments.models import Payment, Refund
from apps.payments.models_refund_cases import RefundCase, RefundPolicy
from apps.payments.money import quantize_money

ZERO = Decimal("0.00")
POLICY_AREAS = frozenset(RefundPolicy.Area.values)
#: Cancellations the space made itself are owed in full, whatever the policy (decisions 60, 72).
FULL_REASONS = {RefundCase.ReasonCode.EVENT_CANCELLED: "event_cancelled_full",
                RefundCase.ReasonCode.STAFF_CANCELLED: "staff_cancelled_full",
                RefundCase.ReasonCode.LOAN_NOT_COLLECTED: "loan_not_collected_full"}
#: The space took an event place away and has no policy: the whole rest is offered to staff (decision 2396).
SPACE_ENDED = "space_ended_no_policy"


def round_down(amount, currency):
    return quantize_money(amount, currency, rounding=ROUND_DOWN)


def precision_ok(amount, currency):
    """Whether `amount` is expressible in the currency at the charge precision."""
    return round_down(amount, currency) == Decimal(amount)


def original_capture_id(payment):
    return (payment.stripe_payment_intent_id if payment.provider == Payment.Provider.STRIPE
            else payment.external_payment_id) or ""


def capture_payment_key(provider_payment_id):
    return sha256(provider_payment_id.encode()).hexdigest()


def capture_for_refund(payment, key):
    flags = payment.capture_flags.filter(
        Q(resolution="refund_case") | Q(refund_case__separate_capture=True),
        provider=payment.provider, kind__in=("late", "duplicate"),
    ).exclude(provider_payment_id="")
    return next((flag for flag in flags if capture_payment_key(flag.provider_payment_id) == key), None)


def has_local_capture_rail(payment):
    # Tenant moves retain capture history and clear checkout/intent/order handles.
    return bool(original_capture_id(payment) or payment.stripe_checkout_session_id or payment.external_order_id)


def provider_capture_for_refund(refund):
    payment = refund.payment
    key = getattr(refund, "capture_payment_key", "")
    if not key:
        return original_capture_id(payment)
    if not has_local_capture_rail(payment):
        return ""
    capture = capture_for_refund(payment, key)
    return capture.provider_payment_id if capture else ""


def refund_capture_keys(payment, capture):
    if capture is None:
        return {""}
    keys = {capture_payment_key(capture.provider_payment_id)}
    if capture.kind == capture.Kind.LATE and capture.provider_payment_id == original_capture_id(payment):
        # Before capture-specific refunds, a late capture used the original anchor.
        keys.add("")
    return keys


def refund_principal(payment, capture=None):
    if capture is not None:
        return capture.captured_amount or ZERO
    if any(flag.kind == flag.Kind.LATE and (flag.refund_case_id or flag.resolution != flag.Resolution.ISSUE_RECEIVED)
           for flag in payment.capture_flags.all()):
        # A cancelled charge promoted by a late capture has no regular collection.
        return ZERO
    # The provider captured another amount: what is held is what can go back (B14-F9). An
    # acknowledged difference was put right outside the ledger, so the charge stands again.
    for flag in payment.capture_flags.all():
        if flag.kind == flag.Kind.MISMATCH and flag.captured_amount is not None:
            if flag.resolution != flag.Resolution.ACKNOWLEDGED:
                return flag.captured_amount
            return payment.amount + _excess_already_refunded(payment, flag)
    return payment.amount


def _excess_already_refunded(payment, flag):
    """Refunds made here before an over-payment was acknowledged came out of the excess first."""
    excess = flag.captured_amount - payment.amount
    if excess <= 0:
        return ZERO
    earlier = Refund.objects.filter(
        payment=payment, status__in=Refund.COUNTED_STATUSES, amended_by__isnull=True, capture_payment_key="",
        created_at__lte=flag.resolved_at,
    ).aggregate(total=Sum("amount"))["total"] or ZERO
    return min(excess, earlier)


def _lost(payment, *, same_currency):
    own = payment.currency.casefold()
    return [row for row in payment.disputes.all() if row.status == "lost"
            and ((row.currency or own).casefold() == own) is same_currency]


def lost_to_dispute(payment):
    """What the bank took back in lost disputes. The provider refuses to refund that money again. A loss
    recorded in another currency is no amount of this charge: see `lost_in_other_currency` (B25-r9 O4)."""
    return sum((row.amount for row in _lost(payment, same_currency=True)), ZERO)


def lost_in_other_currency(payment):
    """Lost disputes nobody can subtract from this charge; staff look them up at the provider."""
    return [{"amount": row.amount, "currency": row.currency} for row in _lost(payment, same_currency=False)]


def unrefunded_balance(payment, *, capture=None):
    """What refunds left of the charge. Whether a ticket, fee or job still stands is asked here: a
    dispute cancels nothing, also a lost one (decision 71)."""
    return max(refund_principal(payment, capture) - Refund.counted_total(payment, capture=capture), ZERO)


def refundable_balance(payment, *, capture=None):
    """The most that can still be given back (B25-r9 F7)."""
    balance = unrefunded_balance(payment, capture=capture)
    return balance if capture is not None or balance <= 0 else max(balance - lost_to_dispute(payment), ZERO)


def row_balance(payment, capture=None):
    """`refundable_balance` from prefetched refunds, disputes and capture flags, so a page costs no query a row."""
    anchors = refund_capture_keys(payment, capture)
    counted = sum((row.amount for row in payment.refunds.all()
                   if row.status in Refund.COUNTED_STATUSES and not hasattr(row, "amended_by")
                   and row.capture_payment_key in anchors), ZERO)
    lost = lost_to_dispute(payment) if capture is None else ZERO
    return max(refund_principal(payment, capture) - counted - lost, ZERO)


def case_capture(case):
    return next(iter(case.capture_flags.all()), None) if case.separate_capture else None


def succeeded_total(payment):
    rows = Refund.objects.filter(payment=payment, status=Refund.Status.SUCCEEDED, amended_by__isnull=True,
                                 capture_payment_key="")
    return sum((row.amount for row in rows), ZERO)


def area_for(payment):
    return SUBJECT_DOMAINS.get(payment.subject_type, "")


def reference_time(payment):
    """When the thing being paid for starts. None means no window applies."""
    if payment.subject_type in (Payment.SubjectType.EVENT_REGISTRATION, Payment.SubjectType.EVENT_DEPOSIT):
        from apps.events.models import EventRegistration
        row = EventRegistration.objects.filter(
            pk=payment.subject_id, event__makerspace_id=payment.makerspace_id,
        ).values("event__starts_at").first()
        return row["event__starts_at"] if row else None
    if payment.subject_type == Payment.SubjectType.BOOKING:
        from apps.bookings.models import Booking
        return Booking.objects.filter(
            pk=payment.subject_id, space__makerspace_id=payment.makerspace_id,
        ).values_list("starts_at", flat=True).first()
    if payment.subject_type in (Payment.SubjectType.EVENT_ORDER, Payment.SubjectType.EVENT_VENUE_FEE):
        from apps.events.cancellation_policy import subject_starts_at
        return subject_starts_at(payment)
    if payment.subject_type in (Payment.SubjectType.SUBMISSION_FEE, Payment.SubjectType.TEAM_REGISTRATION):
        from apps.events.hackathons.team_payments import subject_starts_at as programme_starts_at
        return programme_starts_at(payment)
    return None


def area_policy(payment, area):
    """The space's policy for `area`, or an event's own override (lane L6, G34: the one hook)."""
    if area == RefundPolicy.Area.EVENTS:
        from apps.events.cancellation_policy import override_policy
        override = override_policy(payment)
        if override is not None:
            return override
    return RefundPolicy.objects.filter(makerspace_id=payment.makerspace_id, area=area, plan__isnull=True).first()


def _space_currency(makerspace):
    from apps.payments.models import MakerspacePaymentSettings
    return MakerspacePaymentSettings.for_makerspace(makerspace).default_currency


def assess(payment, *, reason_code, cancelled_at=None, ended_by=None):
    """Return `(due, snapshot)` for a cancellation of `payment`'s subject.

    `ended_by` (event places only): "event" owes everything; "space" owes everything when there is no
    policy to ask (decision 2396). None: the person gave the place up, so without a policy nothing."""
    from apps.payments.refund_case_money import price_lowered, waiting_shares

    cancelled_at = cancelled_at or timezone.now()
    # What waits in a case is owed already and is not offered twice.
    waiting = waiting_shares(payment)
    balance = max(refundable_balance(payment) - waiting, ZERO)
    # Money given back out of the charge itself: an over-capture's excess is not part of it,
    # and an under-capture's shortfall was never refunded.
    charged = min(refund_principal(payment) or payment.amount, payment.amount)
    refunded = max(charged - balance, ZERO)
    lowered = min(price_lowered(payment), refunded)
    cost = payment.amount - lowered
    snapshot = {"assessed_at": cancelled_at.isoformat(), "currency": payment.currency,
                "paid": str(payment.amount), "already_refunded": str(refunded), "balance": str(balance)}
    if lowered or waiting:
        snapshot = {**snapshot, "price_lowered": str(lowered), "waiting": str(waiting)}
    if balance <= 0:
        return ZERO, {**snapshot, "rule": "nothing_left"}
    if reason_code in FULL_REASONS or ended_by == "event":
        rule = FULL_REASONS.get(reason_code) or FULL_REASONS["event_cancelled"]
        return round_down(balance, payment.currency), {**snapshot, "rule": rule}
    area = area_for(payment)
    if area not in POLICY_AREAS:
        return ZERO, {**snapshot, "rule": "no_policy_area"}
    if area == RefundPolicy.Area.MEMBERSHIP:
        found = _membership(payment, cancelled_at, cost)
        if found is None:
            return ZERO, {**snapshot, "rule": "no_reference_time"}
        policy, band, gross, facts = found
        if policy is None:
            return ZERO, {**snapshot, "rule": "no_policy"}
    else:
        policy = area_policy(payment, area)
        if policy is None and ended_by:
            return round_down(balance, payment.currency), {**snapshot, "rule": SPACE_ENDED, "area": area}
        starts_at = reference_time(payment)
        if policy is None or starts_at is None:
            return ZERO, {**snapshot, "rule": "no_policy" if policy is None else "no_reference_time"}
        band, gross, facts = _timed_band(payment, policy, starts_at, cancelled_at, cost)
    fee_currency = _space_currency(payment.makerspace)
    # The fee is written in the space's currency; a charge in another one keeps no fee
    # rather than subtracting a figure in the wrong unit.
    fee = policy.cancellation_fee if fee_currency == payment.currency else ZERO
    due = max(gross - fee - (refunded - lowered), ZERO)
    due = round_down(min(due, balance), payment.currency)
    return due, {
        **snapshot, **facts, "rule": "policy", "area": area, "band": band,
        "cancellation_fee": str(policy.cancellation_fee), "fee_currency": fee_currency,
        "fee_applied": str(fee), "due": str(due),
    }


def _timed_band(payment, policy, starts_at, cancelled_at, cost=None):
    """Events and bookings: how long before the start the cancellation happened."""
    cost = payment.amount if cost is None else cost
    minutes = int((starts_at - cancelled_at).total_seconds() // 60)
    if minutes >= policy.full_before_minutes:
        band, gross = "full", cost
    elif minutes >= policy.partial_before_minutes:
        band, gross = "partial", cost * Decimal(policy.partial_percent) / Decimal(100)
    else:
        band, gross = "none", ZERO
    return band, gross, {"minutes_before_start": minutes, "starts_at": starts_at.isoformat(),
                         "full_before_minutes": policy.full_before_minutes,
                         "partial_before_minutes": policy.partial_before_minutes,
                         "partial_percent": policy.partial_percent}


def _membership(payment, cancelled_at, cost):
    """`(policy, band, gross, facts)` for a term charge; None for dues/admission (request-only)."""
    from apps.payments.refund_policy_membership import membership_band, membership_policy, term_for_payment
    if payment.subject_type not in (Payment.SubjectType.MEMBERSHIP_TERM, Payment.SubjectType.MEMBERSHIP_TERM_START):
        return None
    policy = membership_policy(payment, term_for_payment(payment))
    if policy is None:
        return None, None, None, None
    band, gross, facts = membership_band(payment, policy, cancelled_at, cost)
    return policy, band, gross, facts
