"""The desk says what really happened to the pay link mail (backend-B23 r3 F2)."""
import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.events.orders_pay_link import pay_link
from apps.integrations.mail_outcome import send_now
from apps.integrations.mail_throttles import MailResendThrottle
from apps.integrations.models import EmailLog
from tests.events.collab_helpers import client_for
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
    cache.clear()  # the pause is over
    assert pay_link(registration, actor=staff, send=True)[1]["sent"]
    assert _mails().count() == 2


def test_a_failed_first_mail_does_not_block_the_next(monkeypatch):
    _event, staff, registration = _pending()
    answers = iter([{"sent": False, "reason": "failed"}, {"sent": True, "reason": ""}])
    monkeypatch.setattr("apps.integrations.mail_outcome.send_now", lambda values: next(answers))
    assert not pay_link(registration, actor=staff, send=True)[1]["sent"]
    assert pay_link(registration, actor=staff, send=True)[1]["sent"]


def test_the_pay_link_route_is_throttled(monkeypatch):
    _event, staff, registration = _pending()
    monkeypatch.setattr(MailResendThrottle, "rate", "1/hour", raising=False)
    path = reverse("admin-event-registration-pay-link", kwargs={"pk": registration.pk})
    assert client_for(staff).post(path, {"send": False}, format="json").status_code == 200
    assert client_for(staff).post(path, {"send": False}, format="json").status_code == 429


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
