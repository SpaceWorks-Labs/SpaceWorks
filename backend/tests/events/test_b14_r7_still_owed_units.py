"""What is still to give back for a cancelled place, as one table (backend-B14-r7, decision 2377).

The real cancellation, assessment, share, sweep and price functions run over a small ledger in memory.
No database. A new way of lowering a price or returning money is a new row in `ROWS`.
"""
from unittest.mock import create_autospec
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest
from django.db import transaction

from apps.events import orders_give_back, orders_pricing, orders_settlement, orders_type_change, service_payments
from apps.events.models import EventOrder
from apps.events.orders_errors import OrderRefused
from apps.payments import (
    refund_cancellation, refund_case_sweeper, refund_policy, services_refund_cases, services_refund_partial,
)
from apps.payments.models import Refund, RefundCase
from apps.payments.price_drop import open_items

PK = 9
START = datetime(2027, 1, 10, tzinfo=timezone.utc)


class Rows(list):
    """The few queryset calls the ledger code makes, over plain rows."""

    def filter(self, *_args, **wanted):
        def fits(row):
            return all(getattr(row, key[:-4]) in value if key.endswith("__in") else getattr(row, key) == value
                       for key, value in wanted.items())
        return Rows(row for row in self if fits(row))

    def all(self):
        return self

    def select_for_update(self, **_):
        return self

    def order_by(self, *_):
        return self

    def first(self):
        return self[0] if self else None

    def exists(self):
        return bool(self)


def new_case(payment, *, due_amount, reason_code, kind="due", status="open", policy_snapshot=None, area="events",
             approved=None, approved_amount=None, refund=None, decided_at=None):
    case = NS(payment=payment, pk=len(payment.refund_cases) + 1, kind=kind, status=status, area=area,
              refund=refund, refund_id=None, decided_at=decided_at,
              reason_code=reason_code, due_amount=D(due_amount), separate_capture=False, requested_by_id=None,
              approved_amount=approved_amount or approved, policy_snapshot=policy_snapshot or {}, save=lambda **_: None)
    payment.refund_cases.append(case)
    return case


def lower(amount, *, by="price_drop", status="open", refunded=None):
    """A price drop or a cheaper ticket; `refunded` is what an approval really paid."""
    share = ({"source": "price_drop", "item": f"registration:{PK}"} if by == "price_drop" else
             {"reason_code": "ticket_type_changed", "registration_id": PK})

    def do(world, payment):
        reason = "price_drop" if by == "price_drop" else "ticket_type_changed"
        new_case(payment, due_amount=amount, reason_code=reason, status=status,
                 approved=None if refunded is None else D(refunded),
                 policy_snapshot={"shares": [{**share, "share": str(amount)}]})
        payment.refunded += D(refunded or 0)
    return do


def hand(amount):
    def do(world, payment):
        payment.refunded += D(amount)
        payment.by_hand += D(amount)
    return do


def recorded(amount, *, paid=0):
    """An open item; `paid`: what staff then refunded by hand for it."""
    def do(world, payment):
        when = START - timedelta(days=20)
        world.items[payment.pk] = [NS(created_at=when, action=open_items.RECORDED, meta={"amount": str(amount)})]
        if paid:
            hand(paid)(world, payment)
            world.item_refunds[payment.pk] = [(when + timedelta(days=1), D(paid))]
    return do


class World:
    def __init__(self, monkeypatch, charges, *, percent=100, fee=0, currency="usd", quoted=True,
                 policy=True, ended_by=None):
        self.items, self.item_refunds, self.payments, orders = {}, {}, [], Rows()
        self.space = NS(pk=1)
        event = NS(pk=3, makerspace=self.space, makerspace_id=1, starts_at=START, payment_amount=D(1), timezone_name="UTC")
        for index, (price, rate, *steps) in enumerate(charges):
            if not D(price):
                self.payments.append(None)
                continue
            gross = D(price) * (1 + D(rate))
            payment = NS(
                pk=index + 1, member_id=10 + index, makerspace=self.space, makerspace_id=1, currency=currency,
                amount=gross, status="paid_online", refund_cases=Rows(), refunded=D(0), by_hand=D(0),
                subject_type="event_order" if index else "event_registration", subject_id=index or PK,
                capture_flags=Rows(), disputes=Rows(), tax_snapshot=None if not D(rate) else {
                    "inclusive": False, "entered_amount": str(price),
                    "figures": {"gross": str(gross), "taxable": str(price)}})
            self.payments.append(payment)
            for step in steps:
                step(self, payment)
        self.registration = NS(pk=PK, event=event, cancelled_at=START - timedelta(days=1), is_crew=False,
                               ticket_type_id=7, order_seat=None, quoted_amount=D(charges[0][0]) if quoted else None)
        orders.extend(NS(pk=index, total=D(price), source_registration=self.registration, kind="type_change",
                         status="paid") for index, (price, *_rest) in enumerate(charges[1:], start=1))
        policy = NS(full_before_minutes=0 if percent == 100 else 10**6, partial_before_minutes=0,
                    partial_percent=percent, cancellation_fee=D(fee)) if policy else None
        by_pk = {payment.pk: payment for payment in self.payments if payment}
        patch = monkeypatch.setattr
        patch(transaction.Atomic, "__enter__", lambda _self: None)
        patch(transaction.Atomic, "__exit__", lambda *_: None)
        for module in (orders_give_back, refund_cancellation, services_refund_cases, service_payments):
            if hasattr(module, "lock_makerspaces"):
                patch(module, "lock_makerspaces", create_autospec(module.lock_makerspaces, return_value=None))
        for module in (refund_cancellation, service_payments):
            patch(module, "cancel_pending", lambda **_: self.payments[0], raising=False)
        patch(service_payments, "record_pending_release_failure", self.failed)
        patch(services_refund_cases, "_lock_payment", lambda pk, **_: by_pk[pk])
        patch(services_refund_partial, "_lock_payment", lambda pk, **_: by_pk[pk])
        for module in (services_refund_cases, services_refund_partial):
            patch(module, "record_case", lambda *_a, **_k: None)
            patch(module, "_notify", lambda *_a, **_k: None)
        patch(RefundCase, "objects", Ledger(by_pk))
        patch(EventOrder, "objects", orders)
        patch(orders_pricing, "_registration_payment", lambda _row: self.payments[0])
        patch(orders_settlement, "order_payment", lambda order: self.payments[order.pk])
        patch(Refund, "counted_total", classmethod(lambda _cls, payment, capture=None: payment.refunded))
        patch(open_items, "hand_refunds", lambda payment, since=None: payment.by_hand)
        patch(open_items, "rows_for_registration", lambda *_: self.items)
        patch(open_items, "for_registration", lambda *_: {
            pk: open_items.totals(rows)[(None, None)] for pk, rows in self.items.items()})
        patch(orders_give_back, "who_ended", lambda _row: ended_by)
        patch(open_items, "place_refunds", lambda payment, seat=None: self.item_refunds.get(payment.pk, []))
        patch(refund_policy, "area_policy", lambda *_: policy)
        patch(refund_policy, "_space_currency", lambda _space: currency)
        patch(refund_policy, "reference_time", lambda _payment: START)

    @staticmethod
    def failed(**_):
        raise AssertionError("the cancellation failed")

    def waiting(self):
        return {payment.pk: sum((case.due_amount for case in payment.refund_cases if case.status == "open"), D(0))
                for payment in self.payments if payment}

    def cancel(self, reason="registration_cancelled"):
        """What the cancellation offered on each charge."""
        self.registration.cancelled_at = None if reason == "event_cancelled" else START - timedelta(days=1)
        before = self.waiting()
        service_payments.cancel_for_registration(self.registration, None, reason_code=reason)
        return self.more(before)

    def sweep(self, monkeypatch, reason):
        before, counts = self.waiting(), {"opened": 0, "skipped": 0, "failed": 0}
        monkeypatch.setattr(refund_case_sweeper, "missed_registration_cases", lambda *_a, **_k: [
            (self.registration, reason)])
        refund_case_sweeper._rebuild_registration_cases(self.space, since=None, limit=5, counts=counts)
        assert not counts["failed"]
        return self.more(before)

    def more(self, before):
        return {pk: amount - before[pk] for pk, amount in self.waiting().items() if amount != before[pk]}


class Ledger:
    """`RefundCase.objects` over the cases of every payment of one world."""

    def __init__(self, payments):
        self.payments = payments

    def filter(self, *, payment, **wanted):
        return payment.refund_cases.filter(**wanted)

    def select_for_update(self, **_):
        return self

    def create(self, *, payment, **values):
        return new_case(payment, **values)


#: (name, charges as (price, tax rate, *what happened), offered when all comes back, when half does)
ROWS = [
    ("free", [("0", "0")], {}, {}),
    ("one charge", [("100", "0")], {1: 100}, {1: 50}),
    ("price drop waits", [("100", "0", lower(20))], {1: 80}, {1: 40}),
    ("price drop paid", [("100", "0", lower(20, status="approved", refunded=20))], {1: 80}, {1: 40}),
    ("price drop declined", [("100", "0", lower(20, status="declined"))], {1: 100}, {1: 50}),
    ("price drop cut to 5", [("100", "0", lower(20, status="approved", refunded=5))], {1: 95}, {1: "47.50"}),
    ("price drop as an open item", [("100", "0", recorded(20))], {1: 80}, {1: 40}),
    ("open item paid by hand", [("100", "0", recorded(20, paid=20))], {1: 80}, {1: 40}),
    ("cheaper ticket", [("100", "0", lower(40, by="ticket"))], {1: 60}, {1: 30}),
    ("paid change", [("100", "0"), ("200", "0")], {1: 100, 2: 200}, {1: 50, 2: 100}),
    ("change given back", [("100", "0"), ("200", "0", lower(200, by="ticket"))], {1: 100}, {1: 50}),
    ("free, then a paid change", [("0", "0"), ("200", "0")], {2: 200}, {2: 100}),
    ("free, change partly back", [("0", "0"), ("200", "0", lower(50, by="ticket"))], {2: 150}, {2: 75}),
    ("part by hand", [("100", "0", hand(10))], {1: 90}, {1: 40}),
    ("drop and part by hand", [("100", "0", lower(20), hand(10))], {1: 70}, {1: 30}),
    ("all by hand", [("100", "0", hand(100))], {}, {}),
    ("tax and a drop", [("100", "0.18", lower("23.60"))], {1: "94.40"}, {1: "47.20"}),
    ("tax on the change only", [("100", "0"), ("200", "0.18", lower(236, by="ticket"))], {1: 100}, {1: 50}),
]


def expected(found):
    return {pk: D(value) for pk, value in found.items()}


@pytest.mark.parametrize(("charges", "all_back", "half_back"), [row[1:] for row in ROWS], ids=[row[0] for row in ROWS])
@pytest.mark.parametrize(("reason", "percent"), [
    ("registration_cancelled", 100), ("registration_cancelled", 50), ("event_cancelled", 50)])
def test_a_cancellation_offers_the_rest_once(monkeypatch, charges, all_back, half_back, reason, percent):
    wanted = half_back if reason == "registration_cancelled" and percent == 50 else all_back
    world = World(monkeypatch, charges, percent=percent)
    assert world.cancel(reason) == expected(wanted)
    assert world.cancel(reason) == {}
    assert world.sweep(monkeypatch, reason) == {}


@pytest.mark.parametrize(("charges", "all_back", "half_back"), [row[1:] for row in ROWS], ids=[row[0] for row in ROWS])
@pytest.mark.parametrize("reason", ["registration_cancelled", "event_cancelled"])
def test_the_sweep_offers_what_a_missed_cancellation_would_have(monkeypatch, charges, all_back, half_back, reason):
    world = World(monkeypatch, charges)
    assert world.sweep(monkeypatch, reason) == expected(all_back)
    assert world.sweep(monkeypatch, reason) == {}


def test_places_that_are_owed_nothing_do_not_use_up_the_sweeps_limit(monkeypatch):
    opened, counts = [], {"opened": 0, "skipped": 0, "failed": 0}
    monkeypatch.setattr(refund_case_sweeper, "missed_registration_cases", lambda *_a, **_k: [
        (NS(pk=pk), "registration_cancelled") for pk in (1, 2, 3, 4)])
    monkeypatch.setattr(orders_give_back, "still_owed", lambda row, **_: (["charge"] if row.pk > 2 else [], {}))
    monkeypatch.setattr(orders_give_back, "cancelled_place", lambda row, **_: opened.append(row.pk) or [row])
    monkeypatch.setattr(refund_case_sweeper.rotation, "hour", lambda: 0)
    refund_case_sweeper._rebuild_registration_cases(None, since=None, limit=1, counts=counts)
    assert (opened, counts) == ([3], {"opened": 1, "skipped": 2, "failed": 0})


@pytest.mark.parametrize(("charges", "percent", "offered"), [
    ([("100", "0", lower(20))], 100, {1: 70}),
    ([("100", "0", lower(20))], 50, {1: 30}),
    ([("100", "0"), ("200", "0")], 100, {1: 90, 2: 200}),
])
def test_the_policy_fee_is_kept_once(monkeypatch, charges, percent, offered):
    assert World(monkeypatch, charges, percent=percent, fee=10).cancel() == expected(offered)


def test_a_currency_without_minor_units_is_rounded_down(monkeypatch):
    assert World(monkeypatch, [("3001", "0", lower(1000))], percent=50, currency="jpy").cancel() == {1: D(1000)}


def test_a_ticket_without_a_kept_quote_uses_what_was_charged(monkeypatch):
    """The event's price changed since (1 now); the charge itself says 100."""
    assert World(monkeypatch, [("100", "0", lower(20))], quoted=False).cancel() == {1: D(80)}


def test_the_order_hook_already_took_the_change(monkeypatch):
    world = World(monkeypatch, [("100", "0"), ("200", "0")])
    new_case(world.payments[1], due_amount=200, reason_code="event_cancelled",
             policy_snapshot={"shares": [{"reason_code": "event_cancelled", "share": "200", "order_id": 1}]})
    assert world.cancel("event_cancelled") == {1: D(100)}


@pytest.mark.parametrize(("decided", "accepted_again", "offered"), [
    (3, 2, {1: 100}),  # declined after the rejection, then accepted again: the later cancellation is a new one
    (1, 2, {}),  # declined after that: staff answered this cancellation
    (3, None, {}),
])
def test_a_case_declined_before_the_person_was_accepted_again_hides_nothing(monkeypatch, decided, accepted_again, offered):
    from apps.audit.models import AuditLog

    def rows(*, action, meta__registration_id, created_at__gt, makerspace_id):
        assert (action, meta__registration_id, makerspace_id) == ("event.registration_reaccepted", PK, 1)
        return Rows([1] if accepted_again and START - timedelta(days=accepted_again) > created_at__gt else [])

    monkeypatch.setattr(AuditLog, "objects", NS(filter=rows))
    world = World(monkeypatch, [("100", "0")])
    new_case(world.payments[0], due_amount=100, reason_code="registration_cancelled", status="declined",
             policy_snapshot={"rule": "policy"}, decided_at=START - timedelta(days=decided))
    assert world.cancel() == expected(offered)
    assert world.cancel() == {}


def test_a_cancellation_takes_over_the_members_own_request(monkeypatch):
    """Otherwise the member could take the request back and lose what the cancellation owes."""
    world = World(monkeypatch, [("100", "0")])
    asked = new_case(world.payments[0], due_amount=20, reason_code="member_request", kind="request", policy_snapshot={
        "shares": [{"source": "price_drop", "item": f"registration:{PK}", "share": "20"}]})
    assert world.cancel() == {1: D(80)}
    assert (asked.kind, asked.due_amount, len(world.payments[0].refund_cases)) == ("due", D(100), 1)


@pytest.mark.parametrize(("charges", "price"), [
    ([("100", "0"), ("200", "0.18", lower(236, by="ticket"))], 100),
    ([("100", "0.18", lower("23.60"))], 80),
    ([("100", "0"), ("200", "0.18", lower("23.60"))], 280),
    ([("0", "0"), ("200", "0", lower(80, by="ticket"))], 120),
    ([("100", "0", recorded(20))], 80),
])
def test_money_given_back_lowers_the_price_with_its_own_charges_tax(monkeypatch, charges, price):
    world = World(monkeypatch, charges)
    assert orders_pricing.paid_ticket_price(world.registration)[0] == D(price)


@pytest.mark.parametrize("charges", [[("0", "0"), ("3000", "0")], [("3000", "0")]])
def test_a_ticket_paid_in_another_currency_cannot_be_changed(monkeypatch, charges):
    world = World(monkeypatch, charges, currency="jpy")
    monkeypatch.setattr("apps.payments.pricing.rates.RateCard", lambda *_: NS(currency="usd"))
    monkeypatch.setattr(orders_type_change, "_target", lambda *_: NS(pk=8))
    monkeypatch.setattr(orders_type_change, "new_price", lambda *_: D(10))
    monkeypatch.setattr("apps.payments.pricing.quotes.line", lambda *_a, **_k: pytest.fail("a price was offered"))
    with pytest.raises(OrderRefused) as caught:
        orders_type_change.change_quote(world.registration, object(), 8)
    assert caught.value.detail["code"] == "type_change_not_allowed"
