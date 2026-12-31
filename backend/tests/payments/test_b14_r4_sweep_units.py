"""B14 r4 F3 without a database: a page the request saw closed needs no turn, one sweep goes on
past five rows, and a page without credentials is reported to finance staff once."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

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
    monkeypatch.setattr(terminal_rail_poll.audit, "record",
                        lambda *a, **k: logged.append(a[1]) or SimpleNamespace(pk=len(logged)))
    monkeypatch.setattr(notifications_l5, "notify_checkout_unverifiable", lambda payment, report: told.append(report))
    monkeypatch.setattr(terminal_rail_poll, "unverifiable_pages", lambda *a: [page(), page()])

    terminal_rail_poll.report_unverifiable(page(), lambda _: timezone.now())
    terminal_rail_poll.report_unverifiable(page(), lambda _: timezone.now())

    assert logged == ["payment.checkout_unverifiable"] and told == [1]

    logged_long_ago = logged[:]  # eight days later the week is over
    monkeypatch.setattr(terminal_rail_poll, "AuditLog", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **_: SimpleNamespace(exists=lambda: False))))
    terminal_rail_poll.report_unverifiable(page(), lambda _: timezone.now())
    assert logged_long_ago and told == [1, 2]


def test_each_report_is_a_notice_of_its_own(monkeypatch):
    """B14 r6 F7: the same payment reported twice must not look like one notice sent twice."""
    keys, events = [], []
    monkeypatch.setattr(notifications_l5, "fanout",
                        lambda **kwargs: (keys.append(kwargs["revision"]), events.append(kwargs["event"])))
    monkeypatch.setattr(notifications_l5, "_rendered", lambda *a, **k: "")
    monkeypatch.setattr(notifications_l5, "bag", lambda **_: {})
    payment = SimpleNamespace(pk=4, makerspace=SimpleNamespace(name="Lab"), member=None)
    for report in (11, 12, 12):
        notifications_l5.notify_checkout_unverifiable.__wrapped__(payment, report)
    assert keys[0] != keys[1] and keys[1] == keys[2]
    assert events == ["checkout_unverifiable"] * 3
    notifications_l5.notify_refund_needs_check.__wrapped__(payment, 13)
    assert events[3:] == ["refund_needs_check"] and keys[3] not in keys[:3]


class Sliced(list):
    def select_related(self, *_):
        return self

    def filter(self, *_, **__):
        return self

    def exclude(self, **_):
        return self


def test_only_pages_that_can_still_take_money_are_counted(monkeypatch):
    """Three old Stripe pages have closed by themselves; two Razorpay links are still open."""
    links = [page(Payment.Provider.RAZORPAY, None, f"plink_{n}", "") for n in (1, 2)]
    stripe = [page(session=f"cs_{n}") for n in (1, 2, 3)]
    monkeypatch.setattr(terminal_rail_poll, "settled_attempts", lambda spaces: Sliced(stripe + links))
    monkeypatch.setattr(terminal_rail_poll, "Payment", SimpleNamespace(
        Provider=Payment.Provider, OnlineRail=Payment.OnlineRail, Status=Payment.Status,
        objects=SimpleNamespace(filter=lambda **_: Sliced())))
    monkeypatch.setattr("apps.payments.resolution.source_for_payment", lambda row: None)
    yesterday = timezone.now() - timedelta(days=2)

    assert terminal_rail_poll.unverifiable_pages(1, lambda _: yesterday) == links


def test_an_old_page_without_keys_writes_nothing(monkeypatch):
    """B14 r6 F6: only the provider's own answer ends the turns of a page, so with the keys back
    it is asked and money taken on it is flagged."""
    monkeypatch.setattr(terminal_rail_poll, "record_confirmed_closure", lambda _: pytest.fail("closure written"))
    monkeypatch.setattr(terminal_rail_poll.audit, "record", lambda *a, **k: pytest.fail("audit written"))
    monkeypatch.setattr(notifications_l5, "notify_checkout_unverifiable", lambda *a: pytest.fail("notice sent"))
    terminal_rail_poll.report_unverifiable(page(), lambda _: timezone.now() - timedelta(days=2))
