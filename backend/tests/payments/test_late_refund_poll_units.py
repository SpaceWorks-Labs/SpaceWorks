"""K-13: a provider refund that is still pending after 30 days is asked for weekly, and staff hear of it. No database."""
from unittest.mock import create_autospec
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from django.utils import timezone

from apps.payments import gateway_poll, notifications_l5, resolution

NOW = timezone.now()


@pytest.fixture
def world(monkeypatch):
    state = NS(kept=set(), asked=[], told=[], status="pending")

    def add(key, value, timeout):
        assert timeout == 7 * 24 * 60 * 60
        new = key not in state.kept
        state.kept.add(key)
        return new

    monkeypatch.setattr(gateway_poll, "cache", NS(add=add))
    monkeypatch.setattr(resolution, "source_for_payment", lambda _payment: object())
    monkeypatch.setattr("apps.payments_rail.provider_poll.poll_refund",
                        lambda refund, _source: state.asked.append(refund.pk) or state.status)
    monkeypatch.setattr(gateway_poll, "lock_makerspace", create_autospec(gateway_poll.lock_makerspace, return_value=None))
    monkeypatch.setattr(gateway_poll, "AuditLog", NS(objects=NS(filter=lambda **_: NS(exists=lambda: True))))
    monkeypatch.setattr(gateway_poll, "_flag_pending_refund", gateway_poll._flag_pending_refund.__wrapped__)
    monkeypatch.setattr(notifications_l5, "notify_refund_needs_check", lambda _payment, marker: state.told.append(marker))
    return state


def _refund(days):
    return NS(pk=6, external_refund_id="re_1", created_at=NOW - timedelta(days=days),
              payment=NS(pk=4, makerspace_id=1), payment_id=4, provider="stripe")


def test_after_30_days_it_is_asked_once_a_week_and_staff_are_told(world):
    for _run in range(3):
        assert gateway_poll._poll_refund(_refund(31), NOW) is False
    assert (world.asked.count(6), world.told) == (1, ["still-pending:6"])


def test_before_that_every_run_asks_and_nobody_is_disturbed(world):
    for _run in range(3):
        gateway_poll._poll_refund(_refund(29), NOW)
    assert (world.asked.count(6), world.told) == (3, [])


def test_a_late_answer_still_settles_it(world, monkeypatch):
    settled = []
    monkeypatch.setattr("apps.payments.services_refunds.settle_refund", lambda refund, **facts: settled.append(facts["status"]))
    world.status = "succeeded"
    assert gateway_poll._poll_refund(_refund(90), NOW) is True
    assert (settled, world.told) == (["succeeded"], [])


@pytest.mark.parametrize(("late", "words"), [(True, "payment provider"), (False, "no refund was offered")])
def test_the_notice_says_what_to_check(monkeypatch, late, words):
    monkeypatch.setattr(notifications_l5, "_refund_is_late", lambda _payment: late)
    monkeypatch.setattr(notifications_l5, "staff_link", lambda *_: "")
    monkeypatch.setattr(notifications_l5, "template", lambda *args, **_k: args[4]["subject"].status)
    payment = NS(pk=4, status="paid_online", makerspace=NS(name="Lab"))
    assert words in str(notifications_l5._rendered(payment, "refund_needs_check", "staff"))
