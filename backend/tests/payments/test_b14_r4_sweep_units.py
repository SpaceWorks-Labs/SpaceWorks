"""B14 r4 F3 without a database: a page the request saw closed needs no turn, one sweep goes on
past five rows, and a page without credentials is reported to finance staff once."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from apps.payments import notifications_l5, reconciliation_rail, terminal_rail_poll
from apps.payments.models import Payment


def page(provider=Payment.Provider.STRIPE, rail=None, order="", session="cs_1", intent=""):
    return SimpleNamespace(pk=4, provider=provider, online_rail=rail, external_order_id=order,
                           stripe_checkout_session_id=session, stripe_payment_intent_id=intent,
                           makerspace=1, makerspace_id=1)


@pytest.mark.parametrize("payment, expired_before, closed, confirmed", [
    (page(), None, True, True),
    (page(), None, False, False),
    (page(), "an earlier stamp", True, False),
    (page(Payment.Provider.RAZORPAY, Payment.OnlineRail.NATIVE_PAYMENT_INTENT, "order_1", ""), None, True, False),
    (page(session=""), None, True, False),
])
def test_only_a_close_the_provider_answered_counts(payment, expired_before, closed, confirmed):
    assert reconciliation_rail.provider_confirmed(payment, expired_before, closed) is confirmed


def test_a_sweep_with_quick_answers_handles_more_than_one_page(monkeypatch):
    pages = [[1, 2, 3, 4, 5], [6, 7, 8, 9, 10], [11], [11]]
    monkeypatch.setattr(terminal_rail_poll, "settled_turn", lambda *args: pages.pop(0))
    assert list(terminal_rail_poll.settled_turns("k", None, None, 5)) == list(range(1, 12))


def test_a_sweep_stops_when_its_time_is_used(monkeypatch):
    clock = iter([0, 0, 1000])
    monkeypatch.setattr(terminal_rail_poll.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(terminal_rail_poll, "settled_turn", lambda *args: [1, 2])
    assert list(terminal_rail_poll.settled_turns("k", None, None, 5)) == [1, 2]


def test_a_page_without_credentials_is_reported_once(monkeypatch):
    logged, told = [], []
    monkeypatch.setattr(terminal_rail_poll.transaction, "atomic", nullcontext)
    monkeypatch.setattr(terminal_rail_poll, "lock_audited_rows",
                        lambda rows, **_: SimpleNamespace(get=page))
    monkeypatch.setattr(terminal_rail_poll, "Payment", SimpleNamespace(
        Provider=Payment.Provider, OnlineRail=Payment.OnlineRail,
        objects=SimpleNamespace(select_related=lambda *a: SimpleNamespace(filter=lambda **_: None))))
    monkeypatch.setattr(terminal_rail_poll, "AuditLog", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **_: SimpleNamespace(exists=lambda: bool(logged)))))
    monkeypatch.setattr(terminal_rail_poll.audit, "record", lambda *a, **k: logged.append(a[1]))
    monkeypatch.setattr(notifications_l5, "notify_checkout_unverifiable", told.append)

    terminal_rail_poll.report_unverifiable(page())
    terminal_rail_poll.report_unverifiable(page())

    assert logged == ["payment.checkout_unverifiable"] and len(told) == 1
