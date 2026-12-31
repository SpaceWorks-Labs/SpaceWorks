"""One hosting refund followed at the provider: "already refunded" is read back, our attempt is known by its
mark, a hand-made part is told, a late failure reopens the payment, and a silence that ends is closed. No
database, no network."""
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest
import requests

from apps.managed_hosting import billing_notices, extra_payments, extra_refund_reading

from .test_b25_extra_refund_unconfirmed import PROVIDERS, world  # noqa: F401  (fixture)

SETTINGS = NS(razorpay_key_id="id", secret=lambda name: "s")
Conflict = extra_payments.SpaceControlConflict


class Cache(dict):
    def add(self, key, value, timeout):
        return False if key in self else self.update({key: value}) or True

    def delete(self, key):
        self.pop(key, None)


@pytest.fixture(autouse=True)
def cache(monkeypatch):
    made = Cache()
    monkeypatch.setattr(extra_payments, "cache", made)
    return made


def sweep(world):
    extra_payments.follow_refund(SETTINGS, world.invoice, "p_1")


def row(status, amount=100, mark=None):
    return {"status": status, "amount": amount, **({"notes": {"hosting_attempt": mark}} if mark else {})}


KEY = "hosting-extra-1-p_1-0"


@pytest.mark.parametrize("method", PROVIDERS)
def test_already_refunded_follows_what_the_list_says(world, method):
    world.provider.mode = "already"
    world.provider.refunds.append(row("pending"))  # made by hand, not finished
    world.press(method)
    assert world.state()["pending"] and not world.state()["refunded"]
    world.provider.refunds[0] = row("failed")
    world.hour_later()
    assert not world.state()["refunded"] and world.state()["unconfirmed"]


@pytest.mark.parametrize("method", PROVIDERS)
def test_already_refunded_with_our_refund_pending_then_failed_is_failed(world, method):
    world.press(method)
    world.hour_later()
    world.provider.refunds.append(row("pending", mark=KEY))
    world.hour_later()  # H5: found, so it is no longer "no refund so far"
    assert world.state()["pending"] and not world.state()["unconfirmed"]
    world.provider.refunds[0] = row("failed", mark=KEY)
    sweep(world)
    assert world.state()["failures"] == 1 and not world.state()["refunded"]


@pytest.mark.parametrize("method", PROVIDERS)
def test_already_refunded_with_a_full_succeeded_refund_is_made(world, method):
    world.provider.mode = "already"
    world.provider.refunds.append(row("processed"))
    world.press(method)
    assert world.state()["refunded"]


@pytest.mark.parametrize("method", PROVIDERS)
def test_a_failure_after_a_refusal_at_the_press_is_seen(world, method):
    world.provider.mode = "refuses"
    with pytest.raises(Conflict):
        world.press(method)
    world.provider.mode = "timeout"
    world.press(method)
    world.provider.refunds.append(row("failed", mark="hosting-extra-1-p_1-1"))
    world.hour_later()
    assert world.state()["failures"] == 2 and not world.state()["unconfirmed"]


@pytest.mark.parametrize("method", PROVIDERS)
def test_a_refused_repeat_leaves_the_first_request_unconfirmed(world, method):
    world.press(method)
    world.hour_later()
    world.provider.mode = "refuses"
    with pytest.raises(Conflict):
        world.press(method)
    assert world.state()["unconfirmed"] and not world.state()["failures"]
    world.provider.refunds.append(row("processed", mark=KEY))
    sweep(world)
    assert world.state()["refunded"]
    assert world.told[-1] == "refund-made:p_1:0"


@pytest.mark.parametrize("method", PROVIDERS)
def test_a_part_refunded_by_hand_keeps_the_key_and_is_told(world, method):
    world.press(method)
    world.provider.refunds.append(row("processed", amount=40))
    world.hour_later()
    state = world.state()
    assert state["partial"] and state["returned_minor"] == 40 and not state["failures"]
    assert world.told == ["refund-partial:p_1:0"]
    with pytest.raises(Conflict):
        world.press(method)
    assert len(world.provider.keys) == 1  # nothing more was sent
    assert extra_payments.pending_refunds() == [(world.invoice, "p_1")]
    world.provider.refunds.append(row("processed", amount=60))
    sweep(world)
    assert world.state()["refunded"] and world.told[-1] == "refund-made:p_1:0"


@pytest.mark.parametrize("method", PROVIDERS)
def test_a_made_refund_that_fails_later_is_reopened_and_told(world, cache, method):
    world.provider.mode = "accepts"
    world.press(method)
    sweep(world)
    assert world.state()["refunded"] and not world.told
    world.provider.refunds[0]["status"] = "failed"
    sweep(world)
    assert world.state()["refunded"]  # read once a day
    cache.clear()
    sweep(world)
    assert not world.state()["refunded"] and world.state()["failures"] == 1
    assert world.told == ["refund-reversed:p_1:0"]
    world.press(method)
    assert world.provider.keys[-1] == "hosting-extra-1-p_1-1"


@pytest.mark.parametrize("method", PROVIDERS)
def test_a_made_refund_is_not_read_after_45_days(world, cache, method):
    world.provider.mode = "accepts"
    world.press(method)
    for step in world.log:
        step.created_at -= timedelta(days=46)
    world.provider.refunds[0]["status"] = "failed"
    assert extra_payments.pending_refunds() == []
    sweep(world)
    assert world.state()["refunded"] and not cache


@pytest.mark.parametrize("method", PROVIDERS)
def test_an_unreadable_list_is_told_after_a_day_and_nothing_is_sent_blind(world, monkeypatch, method):
    world.press(method)

    def broken(*_):
        raise requests.ConnectionError("no")

    monkeypatch.setattr(extra_payments, "_read", broken)
    with pytest.raises(requests.ConnectionError):
        sweep(world)
    assert world.state()["pending"]
    for step in world.log:
        step.created_at -= timedelta(days=1)
    with pytest.raises(requests.ConnectionError):
        sweep(world)
    assert world.state()["unreadable"] and world.told == ["refund-unreadable:p_1:0"]
    with pytest.raises(Conflict):
        world.press(method)
    assert len(world.provider.keys) == 1


@pytest.mark.parametrize("method", PROVIDERS)
def test_a_repeat_reads_first_and_does_not_send_what_is_already_there(world, method):
    world.press(method)
    world.hour_later()
    world.provider.refunds.append(row("processed", mark=KEY))
    world.press(method)
    assert world.state()["refunded"] and len(world.provider.keys) == 1


def test_an_in_progress_answer_is_not_a_refusal():
    said = {"error": {"description": "Request failed because another payment operation is in progress."}}
    error = requests.HTTPError(response=NS(status_code=400, json=lambda: said))
    assert not extra_refund_reading.refused(error)
    said["error"]["description"] = "Refund has already been processed."
    assert extra_refund_reading.already_refunded(error)


@pytest.mark.parametrize(("slot", "words"), [
    ("refund-unreadable:p_1:0", "could not be checked"), ("refund-partial:p_1:0", "Only part"),
    ("refund-reversed:p_1:0", "did not go through")])
def test_each_notice_says_what_happened(monkeypatch, slot, words):
    monkeypatch.setattr(billing_notices, "_receipt", lambda _id: NS(meta={"revision": f"2027-01-01:{slot}"}))
    invoices = MagicMock()
    invoices.objects.filter.return_value.values_list.return_value.first.return_value = "INV-1"
    monkeypatch.setattr(billing_notices, "HostingInvoice", invoices)
    envelope = NS(event="hosting_invoice_refund_failed", source_id="1", context={"receipt_id": 1},
                  makerspace=NS(slug="s"))
    assert words in billing_notices.render(envelope)["text"]
    envelope.event = "hosting_invoice_refund_made"
    assert "has now gone through" in billing_notices.render(envelope)["text"]


def test_the_closing_notice_goes_to_those_who_were_told(monkeypatch):
    rows = MagicMock()
    rows.objects.filter.return_value.values_list.return_value = [
        {"revision": "d:refund-unconfirmed:p_1:0", "manager_ids": [4]},
        {"revision": "d:refund-unconfirmed:p_2:0", "manager_ids": [9]}]
    monkeypatch.setattr(billing_notices, "AuditLog", rows)
    assert billing_notices._told_before(1, "p_1") == {4}
    assert "refund_made" in billing_notices.KINDS
