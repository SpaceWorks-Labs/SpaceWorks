"""backend-B14-r7 F1, elsewhere: a price drop on a booking or a membership term never hides its cancellation."""
from unittest.mock import create_autospec
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.payments import refund_policy, refund_policy_membership, services_refund_cases, services_refund_partial
from apps.payments import refund_case_money as module
from apps.payments.models import Payment, Refund, RefundCase

START = datetime(2026, 12, 20, 10, tzinfo=timezone.utc)
DROP = {"source": "price_drop", "item": "booking:4", "share": "20", "after": "80"}
CANCEL = {"rule": "policy", "reason_code": "booking_cancelled", "share": "40"}


def _case(status="open", *, due=20, approved=None, kind="due", shares=(DROP,), separate=False, **snapshot):
    if shares:
        snapshot["shares"] = list(shares)
    return NS(pk=5, status=status, kind=kind, due_amount=D(due), approved_amount=None if approved is None else D(approved),
              reason_code="price_drop", separate_capture=separate, policy_snapshot=snapshot)


def _charge(monkeypatch, cases, *, refunded=0, amount=100, percent=100, fee=0, subject=Payment.SubjectType.BOOKING):
    payment = NS(pk=1, amount=D(amount), currency="usd", subject_type=subject, subject_id=4, makerspace_id=1,
                 makerspace=NS(pk=1), status="paid_online", capture_flags=NS(all=lambda: []),
                 disputes=NS(all=lambda: []), refund_cases=NS(all=lambda: list(cases)))
    monkeypatch.setattr(Refund, "counted_total", classmethod(lambda *_a, **_k: D(refunded)))
    monkeypatch.setattr(refund_policy, "_space_currency", lambda _space: "usd")
    monkeypatch.setattr(refund_policy, "reference_time", lambda _payment: START)
    monkeypatch.setattr(refund_policy, "area_policy", lambda *_: NS(
        full_before_minutes=0 if percent == 100 else 10**6, partial_before_minutes=0, partial_percent=percent,
        cancellation_fee=D(fee)))
    return payment


WAITS, PAID = _case(), _case("approved", approved=20)
TABLE = [
    # cases, refunded, policy percent, fee, what the cancellation still owes
    ((), 0, 50, 0, 50),
    ((WAITS,), 0, 100, 0, 80), ((WAITS,), 0, 50, 0, 40), ((WAITS,), 0, 50, 10, 30), ((WAITS,), 0, 0, 0, 0),
    ((PAID,), 20, 100, 0, 80), ((PAID,), 20, 50, 0, 40),
    ((PAID,), 50, 50, 0, 10),  # 30 more went back outside every case
    ((_case("approval_failed", approved=20),), 0, 50, 0, 40),
    ((_case("declined"),), 0, 100, 0, 100), ((_case("declined"),), 0, 50, 0, 50),
    ((_case("approved", approved=5),), 5, 100, 0, 95), ((_case("approved", approved=5),), 5, 50, 0, D("47.50")),
    ((_case("void"),), 0, 50, 0, 50),
    ((_case(kind="request"),), 0, 50, 0, 40),  # the drop joined the member's own request
    ((_case(kind="request", shares=(), due=0),), 0, 50, 0, 50),  # a plain request offers nothing yet
    ((_case(separate=True, shares=(), due=60),), 0, 50, 0, 50),  # money of another capture
]


@pytest.mark.parametrize(("cases", "refunded", "percent", "fee", "owed"), TABLE)
def test_what_a_cancelled_booking_is_still_owed(monkeypatch, cases, refunded, percent, fee, owed):
    payment = _charge(monkeypatch, cases, refunded=refunded, percent=percent, fee=fee)

    assert refund_policy.assess(payment, reason_code="booking_cancelled", cancelled_at=START - timedelta(days=1))[0] == owed


@pytest.mark.parametrize(("cases", "refunded", "owed"), [
    ((WAITS,), 0, 80), ((PAID,), 20, 80), ((_case("declined"),), 0, 100), ((), 0, 100)])
def test_staff_cancel_owes_everything_that_does_not_wait_already(monkeypatch, cases, refunded, owed):
    payment = _charge(monkeypatch, cases, refunded=refunded)

    assert refund_policy.assess(payment, reason_code="staff_cancelled")[0] == owed


@pytest.mark.parametrize(("cases", "refunded"), [((_case(due=6, shares=({**DROP, "share": "6"},)),), 0),
                                                 ((_case("approved", due=6, approved=6, shares=({**DROP, "share": "6"},)),), 6)])
def test_a_membership_term_is_paid_back_pro_rata_on_the_lowered_price(monkeypatch, cases, refunded):
    """A term of 30 days for 30, lowered by 6 before it began and cancelled after 10 days: 2/3 of 24."""
    payment = _charge(monkeypatch, cases, refunded=refunded, amount=30, subject=Payment.SubjectType.MEMBERSHIP_TERM_START)
    monkeypatch.setattr(refund_policy_membership, "membership_policy", lambda *_: NS(
        full_within_days=3, partial_mode="pro_rata", partial_percent=0, cancellation_fee=D(0)))
    monkeypatch.setattr(refund_policy_membership, "term_for_payment", lambda _payment: NS(
        pk=1, plan_id=1, starts_at=START, ends_at=START + timedelta(days=30), is_lifetime=False))

    assert refund_policy.assess(payment, reason_code="membership_cancelled", cancelled_at=START + timedelta(days=10))[0] == 16


@pytest.mark.parametrize(("case", "assessed"), [
    (WAITS, False), (PAID, False), (_case("declined"), False), (_case(kind="request"), False),
    (_case(kind="request", shares=()), False), (_case(separate=True, shares=()), False),
    (_case(shares=()), True), (_case(rule="policy"), True), (_case(shares=(DROP, CANCEL)), True),
    (_case("declined", shares=(DROP, CANCEL)), True), (_case(kind="request", shares=(CANCEL,)), True)])
def test_only_a_cancellation_counts_as_one(case, assessed):
    assert module.cancellation_assessed(NS(refund_cases=NS(all=lambda: [case]))) is assessed


def test_the_cancellation_joins_the_price_drop_once(monkeypatch):
    payment, added = _charge(monkeypatch, [WAITS], percent=50), []
    monkeypatch.setattr(services_refund_cases, "lock_makerspaces", create_autospec(services_refund_cases.lock_makerspaces, return_value=None))
    monkeypatch.setattr(services_refund_cases, "_lock_payment", create_autospec(services_refund_cases._lock_payment, side_effect=lambda *_a, **_k: payment))
    monkeypatch.setattr(services_refund_cases, "_active", lambda _payment: WAITS)
    monkeypatch.setattr(RefundCase, "objects", NS(filter=lambda **_: NS(exists=lambda: True)))
    monkeypatch.setattr(services_refund_partial, "add_due_share", lambda _payment, **kw: added.append(kw) or "case")
    cancel = lambda: services_refund_cases.open_due_case.__wrapped__(
        payment, reason_code="booking_cancelled", actor=None, cancelled_at=START - timedelta(days=1))

    assert cancel() == "case"
    assert (added[0]["amount"], added[0]["reason_code"], added[0]["take_over"]) == (40, "booking_cancelled", True)
    assert added[0]["snapshot"]["rule"] == "policy"
    payment.refund_cases = NS(all=lambda: [_case(due=60, shares=(DROP, CANCEL))])
    assert (cancel(), len(added)) == (None, 1)


def test_a_request_that_holds_a_price_drop_cannot_be_withdrawn():
    assert services_refund_cases.withdrawable(_case(kind="request", shares=()))
    assert not services_refund_cases.withdrawable(_case(kind="request"))


@pytest.mark.parametrize(("kind", "owed"), [("late", 0), ("duplicate", 100)])
def test_a_charge_that_only_a_late_payment_paid_gets_no_second_case(monkeypatch, kind, owed):
    """Its money has a case of its own. A duplicate payment is extra money, so the charge itself stays owed."""
    from apps.payments.models import PaymentCaptureFlag as Flag

    payment = _charge(monkeypatch, [_case(separate=True, shares=(), due=100)])
    flag = NS(kind=Flag.Kind(kind), refund_case_id=5, resolution="", captured_amount=D(100),
              Kind=Flag.Kind, Resolution=Flag.Resolution)
    payment.capture_flags = NS(all=lambda: [flag])

    assert refund_policy.assess(payment, reason_code="staff_cancelled")[0] == owed


def test_a_case_for_other_money_is_left_out_of_every_query():
    """No database: the text of the queries. PostgreSQL proves the rows in the file beside this one."""
    from apps.events.judging.deposits import _decisions
    from apps.makerspaces.membership_renewals import owed_back
    from apps.makerspaces.models import MembershipTerm

    # Only the part about the cases: a term and a capture flag have a `kind` of their own.
    renewals = str(MembershipTerm.objects.exclude(owed_back()).query).split("EXISTS", 1)[1].split("EXISTS")[0]
    assert "membership_cancelled" in renewals and "separate_capture" in renewals and '"kind"' not in renewals
    assert "separate_capture" in str(Payment.objects.exclude(module.has_due_case()).query)
    assert "withdrawn" in str(_decisions().query)
