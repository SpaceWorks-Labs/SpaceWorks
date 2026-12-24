"""The desk says what really happened to the pay link mail (backend-B23 r3 F2)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events.orders_pay_link import pay_link
from apps.integrations.models import EmailLog
from apps.integrations.mail_outcome import send_now
from tests.events.test_collect_at_desk import _pending

pytestmark = pytest.mark.django_db


def _mails():
    return EmailLog.objects.filter(event="ticket_pay_link").order_by("pk")


def test_a_second_request_later_sends_again_and_a_double_press_says_when_it_went(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    _event, staff, registration = _pending()
    assert pay_link(registration, actor=staff, send=True)[1] == {"sent": True, "reason": ""}
    again = pay_link(registration, actor=staff, send=True)[1]
    assert again["reason"] == "already_sent" and again["sent_at"] and _mails().count() == 1
    _mails().update(created_at=timezone.now() - timedelta(minutes=3))
    assert pay_link(registration, actor=staff, send=True)[1]["sent"]
    assert _mails().count() == 2


def test_a_failed_first_mail_does_not_block_the_next(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    _event, staff, registration = _pending()
    pay_link(registration, actor=staff, send=True)
    _mails().update(status="failed")
    assert pay_link(registration, actor=staff, send=True)[1]["sent"]
    assert _mails().count() == 2


def test_email_off_is_said(monkeypatch):
    _event, staff, registration = _pending()
    monkeypatch.setattr("apps.integrations.dispatch_outbox.email_skip_reason", lambda *a, **k: "email_module_disabled")
    assert pay_link(registration, actor=staff, send=True)[1] == {"sent": False, "reason": "email_off"}


def test_a_resend_that_fails_leaves_the_waiting_mail_alone(monkeypatch):
    _event, _staff, registration = _pending()
    space = registration.event.makerspace
    waiting = EmailLog.objects.create(makerspace=space, to_email="a@example.test", event="ticket_pay_link",
                                      status="pending", source_metadata={"p2_direct": "ticket-pay-link:1:first"})

    def fail(**values):
        raise RuntimeError("queue is down")

    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", fail)
    result = send_now(dict(makerspace=space, to_email="a@example.test", subject="s", text_body="t", stream="events",
                           event="ticket_pay_link", audience="requester", persist_body=False, recipient_id=None,
                           source_kind="", source_id=None,
                           source_metadata={"p2_direct": "ticket-pay-link:1:second"}))
    assert result == {"sent": False, "reason": "failed"}
    waiting.refresh_from_db()
    assert waiting.status == "pending" and EmailLog.objects.filter(status="failed").count() == 1
