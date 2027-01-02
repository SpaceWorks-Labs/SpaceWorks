"""The open payment page of somebody without a place is closed after the commit, outside every lock. No database."""
from types import SimpleNamespace as NS

import pytest

from apps.events import registration_decision_money, services_lifecycle
from apps.operations.cloud_jobs import rotation
from apps.payments import reconciliation_rail, stripe_client, unplaced_checkout
from apps.payments.models import Payment

SPACE = NS(pk=1)


class _Pages:
    """`open_pages` with at most one page in it."""

    def __init__(self, page):
        self.page = page

    def filter(self, **_k):
        return self

    select_related = values_list = lambda self, *_a, **_k: self

    def first(self):
        return self.page


@pytest.fixture
def world(monkeypatch):
    page = Payment(pk=8, makerspace_id=1, status="pending", provider="stripe", online_rail="checkout",
                   external_order_id="cs_1", stripe_checkout_session_id="cs_1", checkout_url="https://pay.test/1")
    state = NS(page=page, closes=True, order=[])
    monkeypatch.setattr(unplaced_checkout, "open_pages", lambda _space: _Pages(state.page))
    monkeypatch.setattr(unplaced_checkout, "assert_write_allowed", lambda _space: None)
    monkeypatch.setattr(unplaced_checkout, "_forget", lambda rail, *_: state.order.append(("forget", rail.payment_id)))
    monkeypatch.setattr(reconciliation_rail, "source_for_payment", lambda _payment: object())
    monkeypatch.setattr(stripe_client, "expire_checkout_session",
                        lambda _source, page: state.order.append(("provider", page)) or state.closes)
    return state


def test_the_provider_answers_before_the_charge_is_locked(world):
    assert unplaced_checkout.close_page(1, 8) is True
    assert world.order == [("provider", "cs_1"), ("forget", 8)]


def test_a_page_the_provider_did_not_close_is_remembered(world):
    world.closes = False
    assert unplaced_checkout.close_page(1, 8) is False
    assert world.order == [("provider", "cs_1")]


def test_nothing_is_asked_when_the_person_has_a_place_again(world):
    world.page = None
    assert unplaced_checkout.close_page(1, 8) is False and world.order == []


def test_the_sweep_goes_on_after_an_error(world, monkeypatch):
    monkeypatch.setattr(rotation, "take", lambda *_a, **_k: [7, 8])
    real = unplaced_checkout.close_page
    monkeypatch.setattr(unplaced_checkout, "close_page", lambda space, pk, *_rest: 1 / 0 if pk == 7 else real(space, pk, *_rest))
    counts = {"released": 0, "failed": 0}
    unplaced_checkout.sweep(SPACE, counts)
    assert counts == {"released": 1, "failed": 1}


@pytest.mark.parametrize("open_charge", [True, False])
def test_a_rejection_keeps_the_charge_and_closes_its_page(monkeypatch, open_charge):
    called = []
    monkeypatch.setattr(registration_decision_money.Payment, "objects", NS(
        filter=lambda **_: NS(exists=lambda: open_charge)))
    monkeypatch.setattr(unplaced_checkout, "close_after_commit", lambda *a: called.append(("page", *a)))
    monkeypatch.setattr(services_lifecycle, "_cancel_open_charges_after_commit", lambda *_a, **k: called.append(("cancel", k)))
    registration_decision_money.after_rejection(NS(makerspace=SPACE, makerspace_id=1), NS(pk=5), "staff")
    assert called == ([("page", 1, 5, "staff")] if open_charge else [("cancel", {"registration_ids": (5,)})])


def test_the_pages_looked_for_are_hosted_open_and_of_people_without_a_place():
    sql = str(unplaced_checkout.open_pages(1).query)
    for part in ("rejected", "waitlisted", "native_payment_intent", '"stripe_checkout_session_expired_at" IS NULL', "pending"):
        assert part in sql
