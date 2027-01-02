"""Money the platform owes a space outlives the space's deletion (decision 2431), and the notices of a
deleted space or with hosting off reach a real address. No database, no network."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.integrations import delivery_content, platform_mail_intents
from apps.makerspaces import lifecycle_purge
from apps.makerspaces.models import Makerspace
from apps.managed_hosting import billing_notices, extra_payments, purge_hold
from apps.space_controls import services_schedule
from config import locale_resolution

SPACE = NS(pk=7)


@pytest.fixture
def money(monkeypatch):
    """One invoice of the space with one extra payment; `item` is its refund state."""
    item = {"reference": "pay_1", "amount_minor": 5000, "currency": "INR", "refunded": False, "refunded_at": None}
    invoices = MagicMock()
    invoices.objects.filter.return_value.order_by.return_value = [NS(pk=1, number="H-1", amount_minor=9000)]
    record = Mock()
    monkeypatch.setattr(purge_hold, "HostingInvoice", invoices)
    monkeypatch.setattr(purge_hold, "extra_payments_for", lambda rows: {1: [item]})
    monkeypatch.setattr(purge_hold, "audit", NS(record=record))
    monkeypatch.setattr(purge_hold, "plans_enabled", lambda: True)
    return NS(item=item, record=record, invoices=invoices)


def test_an_open_extra_payment_refuses_with_reason_amount_and_next_step(money):
    with pytest.raises(purge_hold.PurgeRefusedHostingMoney) as refusal:
        purge_hold.require_returned(SPACE, "root", False)
    text = " ".join(refusal.value.messages)
    assert "still owes" in text and "H-1: 50.00 INR (pay_1), not refunded." in text
    assert "platform billing" in text and not money.record.called
    assert refusal.value.hosting[0]["amount_minor"] == 5000


def test_the_confirmation_is_kept_in_the_platform_audit_log(money):
    purge_hold.require_returned(SPACE, "root", True)
    assert money.record.call_args.args == ("root", "managed_hosting.extra_payment_settled_outside")
    assert money.record.call_args.kwargs == {"makerspace": None, "target": None, "meta": {
        "number": "H-1", "reference": "pay_1", "amount_minor": 5000, "currency": "INR",
        "refunded": False, "returned_minor": 0}}


@pytest.mark.parametrize(("days", "open_rows"), [(1, 1), (46, 0)])
def test_a_made_refund_is_open_for_45_days(money, days, open_rows):
    money.item.update(refunded=True, refunded_at=timezone.now() - timedelta(days=days))
    assert len(purge_hold.owed(SPACE)) == open_rows


def test_with_hosting_off_the_next_step_is_the_provider(money, monkeypatch):
    monkeypatch.setattr(purge_hold, "plans_enabled", lambda: False)
    text = " ".join(purge_hold.hold_lines(SPACE))
    assert "provider's dashboard" in text and "platform billing" not in text


class Admitted(Exception):
    pass


def test_the_purge_is_refused_before_anything_is_deleted_unless_confirmed(money, monkeypatch):
    def admit(*_args):
        raise Admitted

    space = NS(pk=7, lifecycle_state=Makerspace.LifecycleState.ACTIVE, archived_at=timezone.now())
    monkeypatch.setattr(lifecycle_purge, "connection", NS(cursor=lambda: nullcontext(NS(execute=lambda *a: None))))
    monkeypatch.setattr(lifecycle_purge, "require_current_platform_superadmin", lambda actor, lock=False: actor)
    monkeypatch.setattr(lifecycle_purge, "archived_write_authority", admit)
    monkeypatch.setattr("apps.card_designs.org_default_home.rehome_before_purge", lambda *a: None)
    monkeypatch.setattr("apps.makerspaces.lifecycle_purge_money.require_money_settled", lambda row: None)
    monkeypatch.setattr("apps.tenant_migration.moved_out_notice.require_confirmed", lambda *a: None)
    with pytest.raises(purge_hold.PurgeRefusedHostingMoney):
        lifecycle_purge.purge_locked(space, User(pk=1), None)
    with pytest.raises(Admitted):
        lifecycle_purge.purge_locked(space, User(pk=1), None, confirm_hosting_money=True)
    assert money.record.call_count == 1


def test_a_scheduled_purge_waits_a_day_and_asks_for_the_operator_to_be_told(money, monkeypatch):
    now = timezone.now()
    state = NS(purge_due_at=now, schedule_retry_at=None, save=Mock())
    states = MagicMock()
    states.objects.select_for_update.return_value.filter.return_value.first.return_value = state
    later = []
    monkeypatch.setattr(services_schedule, "_space_id", lambda pk: 7)
    monkeypatch.setattr(services_schedule, "control_context", nullcontext)
    monkeypatch.setattr(services_schedule, "SpaceControlState", states)
    monkeypatch.setattr(services_schedule, "is_archived", lambda space: True)
    monkeypatch.setattr(services_schedule, "_dropped_for_move", lambda *a: False)
    monkeypatch.setattr(services_schedule, "_runner", lambda *a: "root")
    monkeypatch.setattr(services_schedule, "transaction", NS(on_commit=lambda call, robust: later.append(call)))
    monkeypatch.setattr(lifecycle_purge, "tenant_purge_scope", lambda pk: nullcontext((SPACE, None)))
    monkeypatch.setattr(lifecycle_purge, "purge_locked", Mock(side_effect=AssertionError("must wait")))
    assert services_schedule.run_purge.__wrapped__(3, now) is False
    assert state.schedule_retry_at == now + timedelta(days=1)
    told = []
    monkeypatch.setattr(extra_payments, "_tell", lambda invoice, slot: told.append(slot))
    later[0]()
    assert told == ["refund-held:pay_1"]  # the notice is written once for each slot


@pytest.fixture
def mail(monkeypatch):
    """The real notice and recipients, up to the mail's address and text. `invoice` belongs to a deleted space."""
    invoice = NS(pk=1, number="H-1", status="void", due_on="2027-01-01", makerspace_id=None, makerspace=None,
                 billing_contact_ids=[], amount_minor=5000, currency="INR")
    rows = MagicMock()
    rows.objects.select_for_update.return_value.get.return_value = invoice
    rows.objects.filter.return_value.first.return_value = invoice
    operator = NS(pk=5, email="root@example.invalid")

    class Found(list):
        def values_list(self, *_args, **_kwargs):
            return [user.pk for user in self]

        def first(self):
            return self[0]

    users = NS(objects=NS(filter=lambda **_: Found([operator])))
    logs = MagicMock()
    logs.objects.filter.return_value.first.return_value = None
    sent, receipts = [], []

    def record(_actor, _action, *, target, meta):
        receipts.append(NS(pk=3, target_id="1", meta=meta))
        return receipts[-1]

    monkeypatch.setattr(billing_notices, "transaction", NS(atomic=nullcontext))
    monkeypatch.setattr(billing_notices, "lock_makerspaces", lambda *a, **k: None)
    monkeypatch.setattr(billing_notices, "HostingInvoice", rows)
    monkeypatch.setattr(billing_notices, "AuditLog", logs)
    monkeypatch.setattr(billing_notices, "User", users)
    monkeypatch.setattr(billing_notices, "audit", NS(record=record))
    monkeypatch.setattr(billing_notices, "_receipt", lambda _id: receipts[-1])
    monkeypatch.setattr(platform_mail_intents, "queue", lambda *a, **k: None)
    monkeypatch.setattr(delivery_content, "render", lambda log, **kwargs: sent.append(kwargs))
    monkeypatch.setattr(locale_resolution, "override_for", lambda *_rest, **_: nullcontext())
    settings_row = MagicMock()
    settings_row.load.return_value.notice_templates = {}
    monkeypatch.setattr("apps.managed_hosting.models.PlatformHostingBillingSettings", settings_row)

    def deliver(plans, slot):
        monkeypatch.setattr(billing_notices, "plans_enabled", lambda: plans)
        assert billing_notices.notify(invoice, "refund_failed", slot=slot)
        assert billing_notices.prepare(NS(source_id="3", recipient_id=5))
        return sent[-1]

    return deliver


def test_the_operator_of_a_deleted_space_gets_the_mail(mail):
    got = mail(True, "refund-reversed:pay_1:0")
    assert got["to_email"] == "root@example.invalid" and "failed" in got["text_body"]


def test_with_hosting_off_the_mail_sends_to_the_provider_not_to_a_hidden_screen(mail):
    got = mail(False, "refund-reversed:pay_1:0")
    assert "provider's dashboard" in got["text_body"] and "Open platform billing" not in got["text_body"]


def test_the_held_deletion_mail_says_why(mail):
    assert "not deleted as scheduled" in mail(True, "refund-held:pay_1")["text_body"]
