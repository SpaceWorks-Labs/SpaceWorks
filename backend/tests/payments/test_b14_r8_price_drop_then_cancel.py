"""PostgreSQL: a cancellation after a price drop, over the real booking and membership workflows."""
from decimal import Decimal as D

import pytest

from apps.bookings import services as booking_services
from apps.events.judging.deposits import _decisions
from apps.makerspaces.membership_plan_services import cancel_term
from apps.makerspaces.membership_renewals import owed_back
from apps.makerspaces.models import MembershipTerm
from apps.payments.models import Payment, RefundCase
from apps.payments.refund_case_sweeper import missed_membership_cases
from apps.payments.services_refund_cases import request_refund, withdraw_request
from apps.payments.services_refund_partial import add_due_share
from apps.payments.exceptions_refunds import RefundCaseConflict
from tests.payments.refund_case_helpers import (
    booking, charge, member, paid_event, policy, registration, space_with_currency,
)
from tests.payments.test_refund_membership_policy import policy as term_policy
from tests.payments.test_refund_membership_policy import setup
from tests.return_helpers import make_member

pytestmark = pytest.mark.django_db


def _drop(payment, amount):
    return add_due_share(payment, amount=D(amount), reason_code="price_drop", actor=None,
                         snapshot={"source": "price_drop", "item": "x:1", "before": "30", "after": str(30 - amount)})


@pytest.mark.parametrize(("staff", "total"), [(False, "18.00"), (True, "30.00")])
def test_a_booking_keeps_its_price_drop_and_owes_the_cancellation(staff, total):
    space = space_with_currency(f"drop-cancel-{staff}")
    policy(space, area="bookings", full=7 * 24 * 60, partial=0, percent=50)
    user = member(f"drop-cancel-{staff}-m", space)
    row, payment = booking(space, user)
    dropped = _drop(payment, 6)

    actor = make_member("drop-cancel-staff", space) if staff else user
    booking_services.cancel_booking(row, actor=actor, member_cancel=not staff)

    case = RefundCase.objects.get(payment=payment)  # 6 lowered, then half of 24, or everything
    assert (case.pk, case.kind, case.due_amount, len(case.policy_snapshot["shares"])) == (dropped.pk, "due", D(total), 2)


def test_a_decided_price_drop_leaves_room_for_a_second_case():
    space = space_with_currency("drop-declined")
    policy(space, area="bookings", full=0, partial=0, percent=0)
    user = member("drop-declined-m", space)
    row, payment = booking(space, user)
    RefundCase.objects.filter(pk=_drop(payment, 6).pk).update(status="declined")

    booking_services.cancel_booking(row, actor=user, member_cancel=True)

    second = RefundCase.objects.get(payment=payment, status="open")
    assert (second.kind, second.reason_code, second.due_amount) == ("request", "booking_cancelled", D("30.00"))


def test_a_cancelled_term_after_a_price_drop_is_opened_once_and_the_sweep_is_quiet():
    space, _plan, covered, payment, now = setup("drop-term")
    term_policy(space)
    _drop(payment, 6)

    cancel_term(make_member("drop-term-staff", space), covered)

    case = RefundCase.objects.get(payment=payment)
    assert D("21.98") <= case.due_amount <= D("22.00")  # 6, and two thirds of 24
    assert missed_membership_cases(space, since=now) == []


def test_the_sweep_finds_a_missed_cancellation_behind_a_price_drop(monkeypatch):
    space, _plan, covered, payment, now = setup("drop-sweep")
    term_policy(space)
    _drop(payment, 6)
    with monkeypatch.context() as patch:
        patch.setattr("apps.payments.refund_cancellation.hold_settled",
                      lambda **_: (_ for _ in ()).throw(RuntimeError("down")))
        cancel_term(make_member("drop-sweep-staff", space), covered)

    assert [row[0].pk for row in missed_membership_cases(space, since=now)] == [payment.pk]


def test_a_request_with_a_price_drop_inside_stays():
    space = space_with_currency("drop-request")
    user = member("drop-request-m", space)
    _row, payment = booking(space, user)
    case = request_refund(payment, member=user, reason="Please")
    _drop(payment, 6)

    with pytest.raises(RefundCaseConflict):
        withdraw_request(case, member=user)
    assert Payment.objects.get(pk=payment.pk).refund_cases.get().status == "open"


def test_an_early_renewal_opens_its_term_after_a_price_drop_but_not_after_a_cancellation():
    _space, _plan, covered, payment, _now = setup("drop-renewal")
    MembershipTerm.objects.filter(pk=covered.renewed_from_id).update(status="expired", renewal_payment=payment)
    blocked = MembershipTerm.objects.filter(owed_back())
    assert not blocked.exists()

    _drop(payment, 6)
    assert not blocked.exists()  # only the difference goes back

    add_due_share(payment, amount=D("24.00"), reason_code="membership_cancelled", actor=None)
    assert [row.pk for row in blocked] == [covered.renewed_from_id]


@pytest.mark.parametrize(("kind", "status", "separate", "decides"), [
    ("due", "open", False, True), ("due", "declined", False, True), ("request", "open", False, True),
    ("request", "approved", False, True), ("request", "declined", False, False),
    ("request", "withdrawn", False, False), ("due", "open", True, False)])
def test_what_decides_a_deposit(kind, status, separate, decides):
    space = space_with_currency("deposit-decides")
    payer = member("deposit-decides-m", space)
    payment = charge(space, payer, subject_type=Payment.SubjectType.EVENT_DEPOSIT,
                     subject_id=registration(paid_event(space), payer).pk)
    RefundCase.objects.create(payment=payment, kind=kind, status=status, separate_capture=separate, area="events",
                              reason_code="member_request", due_amount=D("1.00"))

    assert _decisions().filter(payment=payment).exists() is decides
