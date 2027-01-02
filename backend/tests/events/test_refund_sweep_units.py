"""N2 and the staff notices without a database: every step has its own try, and staff hear about a lasting failure."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest
from django.db import transaction

from apps.events import models, orders_give_back, orders_refunds, refund_sweep, services_write_boundary
from apps.payments import refund_case_sweeper, refund_step_notice

SPACE = NS(pk=1)


def _repeat(**facts):
    refund_case_sweeper._repeat_steps(SPACE, (refund_sweep.order_steps, refund_sweep.programme_steps), **facts)


class _Rows(list):
    def order_by(self, *_):
        return self

    def values_list(self, *_args, **_kwargs):
        return self


def test_one_failing_step_leaves_the_others_their_refund(monkeypatch, caplog):
    done = []

    def step(_event, _actor, *, order_id=None):
        if order_id == 1:
            raise RuntimeError("boom")
        done.append(order_id)

    monkeypatch.setattr(orders_refunds, "refund_step", step, raising=False)
    monkeypatch.setattr(transaction, "on_commit", lambda work, **_more: work())
    monkeypatch.setattr(orders_refunds, "EventOrder", NS(objects=NS(filter=lambda **_: _Rows([1, 2, 3]))))
    orders_refunds.after_event_charges(NS(pk=7), None)
    assert done == [2, 3, None]
    assert [row.message for row in caplog.records] == ["event_order_refund_hook_failed"]


@pytest.mark.parametrize("status", ["registered", "pending_approval", "waitlisted"])
def test_a_step_that_comes_late_leaves_a_place_that_was_given_back(monkeypatch, status):
    monkeypatch.setattr(services_write_boundary, "event_write", lambda work, **_more: work)
    monkeypatch.setattr(models.EventRegistration, "objects", NS(select_related=lambda *_: NS(get=lambda pk: NS(
        pk=pk, status=status, cancelled_at=None))))
    monkeypatch.setattr(orders_refunds, "seat_cancelled", lambda *a, **k: pytest.fail("a standing place was ended"))
    assert orders_refunds.refund_step(NS(pk=7), None, registration_id=5) is None


def test_the_sweep_repeats_every_step_and_counts_a_failure(monkeypatch):
    failed = []
    boom = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    monkeypatch.setattr(refund_sweep, "order_steps", lambda *_a, **_k: iter([
        (("event_order", 4), boom), (("event_order", 5), lambda: "case"), (("event_order", 6), boom)]))
    monkeypatch.setattr(refund_sweep, "programme_steps", lambda *_a, **_k: iter([
        (("submission_fee", 6), lambda: None), (("submission_fee", 7), lambda: pytest.fail("over the limit"))][:1]))
    monkeypatch.setattr(refund_case_sweeper, "step_failed", lambda _space, **charge: failed.append(charge))
    counts = {"opened": 0, "skipped": 0, "failed": 0}
    _repeat(since=None, limit=3, counts=counts)
    assert counts == {"opened": 1, "skipped": 1, "failed": 2}
    assert failed == [{"subject_type": "event_order", "subject_id": pk} for pk in (4, 6)]


def test_steps_that_always_fail_do_not_hide_the_later_ones(monkeypatch):
    """T2: every run takes the next batch, and comes round again, however far apart the runs are."""
    tried = []
    steps = [(("event_order", pk), lambda pk=pk: tried.append(pk)) for pk in range(5)]
    monkeypatch.setattr(refund_sweep, "order_steps", lambda *_a, **_k: iter(steps))
    monkeypatch.setattr(refund_sweep, "programme_steps", lambda *_a, **_k: iter([]))
    for _run in range(3):
        _repeat(since=None, limit=2, counts={"opened": 0, "skipped": 0, "failed": 0})
    assert tried == [0, 1, 2, 3, 4, 0]


def test_a_new_step_goes_before_those_that_keep_failing(monkeypatch):
    """R31 L8: turn-taking must not make a fresh refund wait for a whole round of old ones."""
    tried, waiting = [], [5, 6, 7]
    monkeypatch.setattr(refund_sweep, "order_steps", lambda *_a, **_k: iter(
        [(("event_order", pk), lambda pk=pk: tried.append(pk)) for pk in waiting]))
    monkeypatch.setattr(refund_sweep, "programme_steps", lambda *_a, **_k: iter([]))
    for new in ([], [9], []):
        waiting.extend(new)
        _repeat(since=None, limit=2, counts={"opened": 0, "skipped": 0, "failed": 0})
    assert tried == [5, 6, 7, 9, 5, 6]


def test_a_search_that_fails_leaves_the_others_their_turn(monkeypatch, caplog):
    done, counts = [], {"opened": 0, "skipped": 0, "failed": 0}

    def broken(*_a, **_k):
        yield ("event_order", 1), lambda: done.append(1)
        raise RuntimeError("boom")

    monkeypatch.setattr(refund_sweep, "order_steps", broken)
    monkeypatch.setattr(refund_sweep, "programme_steps", lambda *_a, **_k: iter([(("event_deposit", 2), lambda: done.append(2))]))
    _repeat(since=None, limit=5, counts=counts)
    assert (done, counts["failed"], caplog.records[0].message) == ([2], 1, "refund_sweep_search_failed")


def test_staff_hear_of_the_second_failure_in_a_row_not_of_the_first(monkeypatch):
    store, told = {}, []
    monkeypatch.setattr(refund_step_notice, "cache", NS(
        get=store.get, set=lambda key, value, timeout: store.update({key: value})))
    monkeypatch.setattr(refund_step_notice.Payment, "objects", NS(filter=lambda **_: NS(order_by=lambda *_: NS(
        first=lambda: NS(pk=12)))))
    monkeypatch.setattr(refund_step_notice, "_tell", lambda pk, **facts: told.append((pk, facts)))
    refund_step_notice.step_failed(SPACE, subject_type="event_order", subject_id=4)
    assert told == []
    refund_step_notice.step_failed(SPACE, subject_type="event_order", subject_id=4)
    assert told == [(12, {"failed_step": True})]


@pytest.mark.parametrize(("taken", "would_owe", "told"), [(10, True, True), (10, False, False), (0, True, False)])
def test_staff_hear_when_unnamed_refunds_cover_a_cancelled_place(monkeypatch, taken, would_owe, told):
    from tests.events.test_b14_r7_still_owed_units import World

    world, heard = World(monkeypatch, [("100", "0")]), []
    from apps.events.place_money import place_money
    whole = place_money(world.registration, seat=None)[0]
    monkeypatch.setattr(orders_give_back, "place_money", lambda *_a, **_k: [
        orders_give_back.replace(whole, taken=D(taken))])
    monkeypatch.setattr(orders_give_back, "still_owed", lambda *_a, charges=None, **_k: (
        ([("charge", D(5))] if charges and would_owe else []), {"rule": "policy"}))
    monkeypatch.setattr(refund_step_notice, "not_offered", lambda payment, *, actor: heard.append(payment))
    orders_give_back.cancelled_place.__wrapped__(world.registration, actor=None, seat=NS(pk=3))
    assert bool(heard) is told
