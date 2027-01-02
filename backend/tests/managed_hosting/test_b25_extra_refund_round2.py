"""Round 2 of the hosting refund review (G1 to G7): counted from the last good reading, written on its own
attempt, no old failure reopens, a refused list is no failed job, the closing notice, Razorpay's pages and
the operator of a deleted space. No database, no network."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import pytest
import requests

from apps.managed_hosting import billing_notices, extra_payments, online_lookup

from .test_b25_extra_refund_unconfirmed import PROVIDERS, world  # noqa: F401  (fixture)

SETTINGS = NS(razorpay_key_id="id", secret=lambda name: "s")
KEY = "hosting-extra-1-p_1-"


def sweep(world):
    extra_payments.follow_refund(SETTINGS, world.invoice, "p_1")


def row(status, mark=None, amount=100, ident="rf_1"):
    return {"id": ident, "status": status, "amount": amount,
            **({"notes": {"hosting_attempt": KEY + mark}} if mark else {})}


def broken(*_):
    raise requests.ConnectionError("no")


@pytest.mark.parametrize("method", PROVIDERS)
def test_a_day_is_counted_from_the_last_good_reading(world, monkeypatch, method):
    world.press(method)
    world.provider.refunds.append(row("pending", "0"))
    for step in world.log:
        step.created_at -= timedelta(days=3)
    sweep(world)
    monkeypatch.setattr(extra_payments, "_read", broken)
    with pytest.raises(requests.ConnectionError):
        sweep(world)
    assert not world.state()["unreadable"] and not world.told
    for key in list(world.cache):
        world.cache[key] -= timedelta(days=1)  # the last good reading is now a day old
    with pytest.raises(requests.ConnectionError):
        sweep(world)
    assert world.state()["unreadable"] and world.told == ["refund-unreadable:p_1:0"]


@pytest.mark.parametrize("method", PROVIDERS)
def test_an_old_answer_is_not_written_on_a_new_attempt(world, monkeypatch, method):
    world.press(method)
    world.hour_later()
    real, presses = extra_payments._read, []

    def read_then_the_operator_presses(settings_row, item):
        if presses:
            return real(settings_row, item)
        presses.append(1)
        world.provider.refunds.append(row("failed", "0"))
        answer = real(settings_row, item)  # the hourly job: attempt 0 failed
        world.provider.mode = "timeout"
        world.press(method)  # closes attempt 0 and sends attempt 1 before the job writes
        return answer

    monkeypatch.setattr(extra_payments, "_read", read_then_the_operator_presses)
    sweep(world)
    assert world.state()["failures"] == 1 and world.state()["pending"]


@pytest.mark.parametrize("method", PROVIDERS)
def test_an_earlier_attempts_failure_does_not_reopen_a_later_refund(world, method):
    world.provider.mode = "refuses"
    with pytest.raises(extra_payments.SpaceControlConflict):
        world.press(method)
    world.provider.mode = "accepts"
    world.press(method)
    world.provider.refunds[:] = [row("failed", "0")]  # attempt 1 is not in the list yet
    sweep(world)
    assert world.state()["refunded"]


@pytest.mark.parametrize("method", PROVIDERS)
def test_a_hand_made_refund_that_fails_later_still_reopens(world, method):
    world.provider.mode = "already"
    old, hand = row("failed", ident="rf_old"), row("processed", ident="rf_hand")
    world.provider.refunds.extend([old, hand])
    world.press(method)
    sweep(world)
    assert world.state()["refunded"]  # the failure seen when it was recorded as made says nothing
    hand["status"] = "failed"
    world.cache.clear()
    sweep(world)
    assert not world.state()["refunded"]


@pytest.mark.parametrize("method", PROVIDERS)
def test_a_refused_list_is_asked_once_a_day_and_does_not_fail_the_job(world, monkeypatch, method):
    world.provider.mode = "accepts"
    world.press(method)
    error = requests.HTTPError(response=NS(status_code=404, json=lambda: {}))
    read = Mock(side_effect=error)
    monkeypatch.setattr(extra_payments, "_read", read)
    invoice = world.invoice
    invoice.makerspace_id = None
    rows = MagicMock()
    rows.objects.filter.return_value.exclude.return_value.order_by.return_value = []
    rows.objects.exclude.return_value.order_by.return_value = []
    noted = Mock()
    monkeypatch.setattr(online_lookup, "HostingInvoice", rows)
    monkeypatch.setattr(online_lookup, "PlatformHostingBillingSettings", MagicMock())
    monkeypatch.setattr(online_lookup, "pending_refunds", lambda: [(invoice, "p_1")])
    monkeypatch.setattr(online_lookup, "permitted", lambda _: nullcontext())
    monkeypatch.setattr(online_lookup, "note_failure", noted)
    online_lookup.unpaid_pages()
    online_lookup.unpaid_pages()
    assert read.call_count == 1 and not noted.called
    world.cache.clear()
    read.side_effect = requests.ConnectionError("no")  # no answer at all is still a failed job
    online_lookup.unpaid_pages()
    assert noted.call_count == 1
    for count, status in enumerate((401, 403), start=2):  # refused keys are a failed job (J2)
        world.cache.clear()
        read.side_effect = requests.HTTPError(response=NS(status_code=status, json=lambda: {}))
        online_lookup.unpaid_pages()
        assert noted.call_count == count


@pytest.mark.parametrize("method", PROVIDERS)
def test_a_success_after_did_not_go_through_is_closed(world, method):
    world.provider.mode = "accepts"
    world.press(method)
    world.provider.refunds[0]["status"] = "failed"
    sweep(world)
    world.press(method)
    assert world.told == ["refund-reversed:p_1:0", "refund-made:p_1:1"]


def test_razorpay_is_asked_for_every_page(monkeypatch):
    pages = [[row("processed", amount=1)] * 100, [row("processed", amount=50)]]
    get = Mock(side_effect=lambda url, params, **_: Mock(json=lambda: {"items": pages[params["skip"] // 100]}))
    monkeypatch.setattr(requests, "get", get)
    item = {"reference": "p_1", "method": "online_razorpay", "amount_minor": 150}
    assert extra_payments._read(SETTINGS, item) == "done"
    assert [call.kwargs["params"] for call in get.call_args_list] == [{"count": 100, "skip": 0},
                                                                     {"count": 100, "skip": 100}]


@pytest.mark.parametrize(("plans", "space"), [(False, 7), (True, None)])
def test_the_operator_hears_of_a_late_failure_without_a_space_or_plans(monkeypatch, plans, space):
    from apps.integrations import platform_mail_intents

    invoice = NS(pk=1, status="void", due_on="2027-01-01", makerspace_id=space, makerspace=None,
                 billing_contact_ids=[])
    rows = MagicMock()
    rows.objects.select_for_update.return_value.get.return_value = invoice
    logs = MagicMock()
    logs.objects.filter.return_value.first.return_value = None
    users = MagicMock()
    users.objects.filter.return_value = [NS(pk=5)]
    record, queue = Mock(return_value=NS(pk=3)), Mock()
    monkeypatch.setattr(billing_notices, "plans_enabled", lambda: plans)
    monkeypatch.setattr(billing_notices, "transaction", NS(atomic=nullcontext))
    monkeypatch.setattr(billing_notices, "lock_makerspaces", lambda *a, **k: None)
    monkeypatch.setattr(billing_notices, "HostingInvoice", rows)
    monkeypatch.setattr(billing_notices, "AuditLog", logs)
    monkeypatch.setattr(billing_notices, "User", users)
    monkeypatch.setattr(billing_notices, "audit", NS(record=record))
    monkeypatch.setattr(billing_notices, "recipients", lambda row: ({4}, {5}))
    monkeypatch.setattr(platform_mail_intents, "queue", queue)
    assert billing_notices.notify(invoice, "refund_failed", slot="refund-reversed:p_1:0")
    meta = record.call_args.kwargs["meta"]
    assert meta["manager_ids"] == [] and meta["operator_ids"] == [5]
    assert queue.call_count == 1
    assert billing_notices.notify(invoice, "issued") is None
