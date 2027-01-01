"""Private mails (never stored) are really handed over, by each caller (backend-B23 r2 F1).

No database: the storage under `dispatch_email` is replaced, its own guards are not.
"""
from contextlib import nullcontext
from datetime import datetime, timezone
from types import SimpleNamespace as Obj

import pytest
from django.db import transaction

from apps.integrations.models_contract import NotificationEnvelope

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


class Empty:
    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return None

    def exists(self):
        return False


SPACE = Obj(pk=7, name="Space", timezone="UTC", refresh_from_db=lambda **_: None)
MEMBER = Obj(pk=3, email="member@example.test", refresh_from_db=lambda **_: None)


@pytest.fixture
def mail(monkeypatch):
    seen = Obj(hooks=[], reserved=[], queued=[])
    patch = monkeypatch.setattr
    patch(transaction, "on_commit", lambda hook, **_: seen.hooks.append(hook))
    patch("apps.operations.notifications_p2.scoped", lambda *a, **k: Empty())
    patch(NotificationEnvelope, "objects", Empty())
    patch("apps.integrations.dispatch_outbox.email_skip_reason", lambda *a, **k: "")
    patch("apps.integrations.notification_builtin.reserve_email_log", lambda *a, **k: (False, None))
    patch("apps.integrations.document_email_dispatch.reserve_document_log", lambda *a, **k: (False, None))

    def reserve(values):
        seen.reserved.append(values)
        return Obj(pk=1, id=1, status="pending", event=values["event"], error="", source_metadata={},
                   refresh_from_db=lambda **_: None)

    patch("apps.integrations.dispatch_outbox._reserve_email", reserve)
    patch("apps.integrations.transient_mail.queue_email", lambda log, **kwargs: seen.queued.append(kwargs) or True)
    patch("apps.makerspaces.platform.module_enabled", lambda *a: True)
    patch("apps.makerspaces.website_directory.public_url", lambda *a: "https://space.example.test/order")
    patch("apps.makerspaces.local_time.to_local", lambda space, value: value)
    patch("apps.shop.notices.override_for", lambda **_: nullcontext())
    patch("apps.shop.notices._copy", lambda order, event: ("Subject", "Text"))
    return seen


def _order():
    return Obj(pk=1, makerspace=SPACE, buyer_id=None, guest_email="guest@example.test", status="paid",
               status_secret="s" * 32)


def guest_order(patch):
    from apps.shop.notices import buyer_notice
    buyer_notice.__wrapped__(_order(), "shop_order_placed")


def till_receipt(patch):
    from apps.shop.receipt_mail import send_receipt
    patch.setattr("apps.shop.receipt_mail.override_for", lambda **_: nullcontext())
    assert send_receipt(_order(), "typed@example.test") == {"sent": True, "reason": ""}


def guest_gift(patch):
    from apps.payments.donations import notices
    patch.setattr(notices, "require_fundraising_locked", lambda space, *_rest, **_: space)
    notices._send.__wrapped__(SPACE, Obj(pk=2), "donation_received", account=None, email="giver@example.test",
                              subject="Thank you", text="Text", link="https://x.test/gift", marker=NOW)


def pay_link(patch):
    from apps.payments import pay_links
    patch.setattr(pay_links, "link_url", lambda token: "https://x.test/pay/" + token)
    payment = Obj(makerspace=SPACE, currency="inr", amount="10.00", subject_label="Laser time")
    pay_links._send(payment, "tok", "payer@example.test", Obj(pk=4, expires_at=NOW))


def ticket_pay_link(patch):
    from apps.events import orders_pay_link
    charge = Obj(pk=5, makerspace=SPACE, currency="inr", amount="10.00")
    patch.setattr("apps.events.services_checkin.pending_ticket_charge", lambda row: charge)
    patch.setattr("apps.payments.availability.online_payments_enabled", lambda *a: False)
    patch.setattr(orders_pay_link, "member_payments_url", lambda space: "https://x.test/me")
    patch.setattr(orders_pay_link, "makerspace_write_boundary", lambda *a, **k: nullcontext())
    patch.setattr(orders_pay_link, "record", lambda *a, **k: None)
    patch.setattr(orders_pay_link, "_words", lambda *a: ("Subject", "Text"))
    event = Obj(makerspace=SPACE, makerspace_id=7, title="Workshop")
    orders_pay_link.pay_link(Obj(pk=6, member_id=3, member=MEMBER, event=event), actor=None, send=True)


def ticket_transfer(patch):
    from apps.events import transfers
    patch.setattr(transfers, "accept_url", lambda token, space: "https://x.test/accept/" + token)
    sender = Obj(display_name="Ann")
    transfers.send_offer(Obj(pk=8, makerspace=SPACE, registration=Obj(event=Obj(title="Workshop", timezone_name="UTC")),
                             from_member=sender, to_email="friend@example.test", token_digest="d" * 64,
                             expires_at=NOW), "tok")


CALLERS = [guest_order, till_receipt, guest_gift, pay_link, ticket_pay_link, ticket_transfer]


@pytest.mark.parametrize("caller", CALLERS)
def test_each_private_mail_reaches_the_worker_and_stores_no_body(caller, mail, monkeypatch):
    caller(monkeypatch)
    for hook in mail.hooks:
        hook()
    assert len(mail.queued) == 1 and mail.queued[0]["text_body"]
    assert mail.reserved[0]["text_body"] == mail.reserved[0]["html_body"] == ""


def test_a_mail_that_cannot_be_queued_stays_on_the_log_as_failed(mail, monkeypatch):
    def refuse(values):
        raise RuntimeError("secret detail")

    kept = []
    monkeypatch.setattr("apps.integrations.dispatch_outbox._reserve_email", refuse)
    monkeypatch.setattr("apps.integrations.dispatch_outbox._create_email_log", lambda **values: kept.append(values))
    pay_link(monkeypatch)
    mail.hooks[0]()
    (row,) = kept
    assert (row["status"], row["to_email"]) == ("failed", "payer@example.test")
    assert row["text_body"] == "" and row["email_retryable"] is False
    assert row["error"] == "email_delivery_failed:RuntimeError"
