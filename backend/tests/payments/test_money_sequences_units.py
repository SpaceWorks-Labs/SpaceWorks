"""The steps a charge can go through, as one table (money review of 26 December 2026). No database.

Every row pays 100, does the steps in order with the real money functions, and says what staff are asked
to give back in the end. A place of an event and a booking share the rows, so both keep one answer. What
needs places of an order, a provider or row locks is in the PostgreSQL files beside this one:
`test_money_review_pg.py`, `tests/events/test_refund_sweep_pg.py`, `test_b14_refund_reversal.py`.
"""
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.payments import refund_policy, refund_reversal, services_refund_cases, services_refund_partial
from tests.events.test_b14_r7_still_owed_units import PK, START, World, hand, new_case

ON_ITS_WAY = 77


class Money(World):
    """One charge of 100 for a place of an event, or for a booking."""

    def __init__(self, monkeypatch, subject, percent, fee=0):
        super().__init__(monkeypatch, [("100", "0")], percent=percent, fee=fee)
        self.payment, self.booking = self.payments[0], subject == "booking"
        if self.booking:
            self.payment.subject_type = "booking"
        monkeypatch.setattr(refund_reversal, "_ended_since", lambda *_: False, raising=False)
        monkeypatch.setattr(refund_reversal.AuditLog, "objects", NS(filter=lambda **_: NS(
            values_list=lambda *_a, **_k: self.voided)))
        self.voided = []

    def open_case(self):
        return self.payment.refund_cases.filter(status__in=("open", "approval_failed")).first()

    def refund(self, amount):
        return NS(pk=ON_ITS_WAY, payment=self.payment, amount=D(amount), amends=None, amends_id=None,
                  capture_payment_key="", external_refund_id="re_1", not_found_at=None, created_at=START)

    def run(self, step):
        name, _, value = step.partition(" ")
        getattr(self, name)(*([value] if value else []))

    def drop(self, amount):
        services_refund_partial.add_due_share(self.payment, amount=D(amount), reason_code="price_drop", actor=None,
                                              snapshot={"source": "price_drop", "item": f"registration:{PK}"})

    def approve(self):
        case = self.open_case()
        case.status, case.approved_amount = "approved", case.due_amount
        self.payment.refunded += case.due_amount

    def decline(self):
        self.open_case().status = "declined"

    def hand(self, amount):
        hand(amount)(self, self.payment)

    def sending(self, amount):
        """A refund outside every case is on its way: it counts as gone."""
        self.hand(amount)
        case = self.open_case()
        if case is not None and refund_policy.refundable_balance(self.payment) <= 0:
            case.status, self.voided = "void", [case.pk]

    def fails(self, amount):
        self.hand(-D(amount))
        refund_reversal.return_direct_refund(self.refund(amount), [], actor=None)

    def fails_later(self, amount):
        """It had been confirmed; the provider takes that back."""
        self.hand(-D(amount))
        refund_reversal._return_to_staff(self.payment, NS(**{**self.refund(amount).__dict__, "amends_id": ON_ITS_WAY,
                                                             "amends": self.refund(amount)}), [], actor=None)

    def approval_fails(self):
        case = self.payment.refund_cases.filter(status="approved").first()
        self.payment.refunded -= case.approved_amount
        case.status = "approval_failed"

    def lost(self, amount, currency="usd"):
        self.payment.disputes.append(NS(status="lost", amount=D(amount), currency=currency))

    def lost_elsewhere(self, amount):
        self.lost(amount, "eur")

    def asks(self):
        new_case(self.payment, due_amount=0, reason_code="member_request", kind="request")

    def cancel(self):
        self._cancel("booking_cancelled", "registration_cancelled")

    def space_cancels(self):
        self._cancel("staff_cancelled", "event_cancelled")

    def _cancel(self, booking_reason, place_reason):
        if self.booking:
            services_refund_cases.open_due_case.__wrapped__(self.payment, reason_code=booking_reason, actor=None,
                                                            cancelled_at=START - timedelta(days=1))
        else:
            World.cancel(self, place_reason)


@pytest.fixture(autouse=True)
def _no_notice(monkeypatch):
    monkeypatch.setattr("apps.payments.notifications_refund_cases.notify_refund_case", lambda *_: None)


#: (steps, percent the policy gives back, waits for staff, really given back)
ROWS = [
    ("cancel", 50, 50, 0),
    ("cancel, cancel", 50, 50, 0),
    ("drop 20, cancel", 50, 60, 0),
    ("drop 20, cancel, cancel", 50, 60, 0),
    ("drop 20, approve, cancel", 50, 40, 20),
    ("drop 20, decline, cancel", 50, 50, 0),
    ("hand 10, cancel", 50, 40, 10),
    ("hand 60, cancel", 50, 0, 60),
    ("drop 20, approve, hand 5, cancel", 50, 35, 25),
    ("drop 20, space_cancels", 50, 100, 0),
    ("cancel, approve, approval_fails", 50, 50, 0),
    ("asks, cancel", 50, 50, 0),
    # A refund outside every case that did not arrive is owed again, and it is no cancellation.
    ("hand 10, drop 20, fails_later 10", 50, 30, 0),
    ("hand 10, drop 20, fails_later 10, cancel", 50, 60, 0),
    ("hand 10, drop 20, fails_later 10, space_cancels", 50, 100, 0),
    ("hand 10, fails_later 10, cancel", 50, 50, 0),
    ("drop 20, decline, hand 10, fails_later 10, cancel", 50, 50, 0),
    # Cancelled while a refund was on its way, and that refund failed.
    ("sending 100, cancel, fails 100", 50, 100, 0),
    ("sending 100, space_cancels, fails 100", 50, 100, 0),
    ("sending 60, cancel, fails 60", 50, 60, 0),
    ("sending 30, cancel, fails 30", 50, 50, 0),
    ("drop 20, sending 100, fails 100", 50, 20, 0),
    ("sending 10, fails 10, cancel", 50, 50, 0),
    # A lost dispute took money back itself; one in another currency is only shown to staff.
    ("drop 20, lost 30, cancel", 50, 30, 0),
    ("lost_elsewhere 30, cancel", 50, 50, 0),
]


@pytest.mark.parametrize("subject", ["place", "booking"])
@pytest.mark.parametrize(("steps", "percent", "waits", "given"), ROWS, ids=[row[0] for row in ROWS])
def test_what_staff_are_asked_to_give_back(monkeypatch, subject, steps, percent, waits, given):
    money = Money(monkeypatch, subject, percent)
    for step in steps.split(", "):
        money.run(step)

    case = money.open_case()
    assert (case.due_amount if case else 0, money.payment.refunded) == (waits, given)
    active = money.payment.refund_cases.filter(status__in=("open", "approval_failed"))
    assert len(active) <= 1 and waits + given <= 100


@pytest.mark.parametrize("subject", ["place", "booking"])
def test_a_cancellation_that_was_taken_back_can_happen_again(monkeypatch, subject):
    money = Money(monkeypatch, subject, 50)
    money.cancel()
    money.open_case().status = "void"  # accepted again after a rejection
    money.cancel()
    assert money.open_case().due_amount == 50


def test_a_late_success_takes_its_amount_out_of_the_case_again(monkeypatch):
    """The refund was given up, joined the waiting case, and the provider made it after all."""
    money = Money(monkeypatch, "booking", 50)
    monkeypatch.setattr(refund_reversal, "_ended_since", lambda *_: True, raising=False)
    money.sending(30)
    money.cancel()
    money.fails(30)
    assert money.open_case().due_amount == 50

    money.hand(30)
    refund_reversal.paid_after_all(money.refund(30), actor=None)
    refund_reversal.paid_after_all(money.refund(30), actor=None)

    assert money.open_case().due_amount == 20
    assert services_refund_cases.cancellation_assessed(money.payment)


@pytest.mark.parametrize(("external", "looked_for", "ended", "case"), [
    ("re_1", None, False, True), (None, START, False, True), (None, None, True, True), (None, None, False, False)])
def test_a_refusal_on_the_spot_needs_no_case(monkeypatch, external, looked_for, ended, case):
    money = Money(monkeypatch, "booking", 50)
    monkeypatch.setattr(refund_reversal, "_ended_since", lambda *_: ended, raising=False)
    refund = money.refund(10)
    refund.external_refund_id, refund.not_found_at = external, looked_for

    refund_reversal.return_direct_refund(refund, [], actor=None)

    assert (money.open_case() is not None) is case
    if case:
        opened = money.open_case()
        assert (opened.reason_code, opened.refund, opened.status) == ("provider_refund_failed", refund, "approval_failed")


@pytest.mark.parametrize("closed", [True, False])
@pytest.mark.parametrize("subject_type", ["submission_fee", "team_registration", "event_deposit"])
def test_a_closed_programme_charge_counts_as_ended(monkeypatch, subject_type, closed):
    from apps.events.programme_charges import CLOSE_ACTIONS

    def rows(**wanted):
        assert wanted == {"makerspace_id": 1, "action": CLOSE_ACTIONS[subject_type], "target_type": "payments.payment",
                          "target_id": "4", "created_at__gte": START}
        return NS(exists=lambda: closed)

    monkeypatch.setattr(refund_reversal.AuditLog, "objects", NS(filter=rows))
    payment = NS(pk=4, makerspace_id=1, subject_type=subject_type, subject_id=9)
    assert refund_reversal._ended_since(payment, START) is closed


def test_closing_a_charge_with_nothing_left_leaves_its_entry(monkeypatch):
    from apps.events import programme_charges

    entries, payment = [], NS(pk=4, status="paid_online", amount=D(100))
    monkeypatch.setattr("apps.payments.reconciliation.cancel_pending", lambda **_: payment)
    monkeypatch.setattr(services_refund_partial, "add_due_share", lambda *_a, **_k: None)
    monkeypatch.setattr(programme_charges, "_has_due_case", lambda _payment: False)
    monkeypatch.setattr(programme_charges, "record", lambda _actor, action, *, meta, **_: entries.append((action, meta)))
    assert programme_charges.close_charge.__wrapped__(
        event=NS(pk=3, makerspace=NS(pk=1)), subject_type="event_deposit", subject_id=9, actor=None,
        reason_code="registration_cancelled", audit_action="event.deposit.closed") is None
    assert entries == [("event.deposit.closed", {
        "event_id": 3, "payment_id": 4, "status": "paid_online", "refund_case_id": None})]


def test_a_refund_of_a_case_or_of_another_capture_opens_nothing_more(monkeypatch):
    money = Money(monkeypatch, "booking", 50)
    refund_reversal.return_direct_refund(money.refund(10), ["its own case"], actor=None)
    separate = money.refund(10)
    separate.capture_payment_key = "pi_2"
    refund_reversal.return_direct_refund(separate, [], actor=None)
    assert money.open_case() is None


@pytest.mark.parametrize(("waiting", "left", "shown"), [(0, 100, ["20", "15"]), (100, 100, []), (70, 100, ["20", "10"]), (0, 0, [])])
def test_open_items_never_ask_for_more_than_the_charge_still_holds(monkeypatch, waiting, left, shown):
    from apps.payments.models import Payment
    from apps.payments.price_drop import open_items

    case = NS(status="open", separate_capture=False, due_amount=D(waiting))
    payment = NS(pk=1, amount=D(100), currency="usd", subject_label="", refund_cases=NS(all=lambda: [case]))
    rows = [NS(created_at=START, meta={"registration_id": place, "payment_id": 1}) for place in (1, 2)]
    monkeypatch.setattr(open_items, "_rows", lambda *_a, **_k: rows)
    monkeypatch.setattr(Payment, "objects", NS(filter=lambda **_: [payment]))
    monkeypatch.setattr(open_items, "_place", lambda *_: None)
    monkeypatch.setattr(open_items, "outstanding", lambda _payment, found, _seat: open_items.Standing(
        open=D(20 if found[0].meta["registration_id"] == 1 else 15)))
    monkeypatch.setattr(refund_policy, "refundable_balance", lambda _payment, **_more: D(left))

    assert [item["amount"] for item in open_items.open_items(1)] == shown
