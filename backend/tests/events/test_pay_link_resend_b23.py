"""The desk says what really happened to the pay link mail (backend-B23 r3 F2)."""
import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.orders_pay_link import _added_by, pay_link
from apps.integrations.mail_outcome import send_now
from apps.integrations.mail_throttles import MailResendThrottle
from apps.integrations.models import EmailLog
from apps.makerspaces.module_install import uninstall_module
from tests.events.collab_helpers import client_for
from tests.events.test_collect_at_desk import _pending

pytestmark = pytest.mark.django_db


def _email_on(registration):
    space = registration.event.makerspace
    space.enabled_modules = sorted({*space.enabled_modules, "email"})
    space.save(update_fields=["enabled_modules"])


def _mails():
    return EmailLog.objects.filter(event="ticket_pay_link").order_by("pk")


def test_a_second_request_later_sends_again_and_a_double_press_says_when_it_went(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    _event, staff, registration = _pending()
    _email_on(registration)
    assert pay_link(registration, actor=staff, send=True)[1] == {"sent": True, "reason": ""}
    again = pay_link(registration, actor=staff, send=True)[1]
    assert again["reason"] == "already_sent" and again["sent_at"] and _mails().count() == 1
    cache.clear()  # the pause is over
    assert pay_link(registration, actor=staff, send=True)[1]["sent"]
    assert _mails().count() == 2
    emailed = AuditLog.objects.filter(action="event.pay_link_issued").order_by("pk").values_list("meta__emailed", flat=True)
    assert list(emailed) == [True, False, True]


def test_a_failed_first_mail_does_not_block_the_next(monkeypatch):
    _event, staff, registration = _pending()
    answers = iter([{"sent": False, "reason": "failed"}, {"sent": True, "reason": ""}])
    monkeypatch.setattr("apps.integrations.mail_outcome.send_now", lambda values: next(answers))
    assert not pay_link(registration, actor=staff, send=True)[1]["sent"]
    assert pay_link(registration, actor=staff, send=True)[1]["sent"]


@pytest.mark.parametrize("creator,words", [("member", "You signed up for"), ("staff", "added you to")])
def test_the_mail_says_what_really_happened(monkeypatch, creator, words):
    _event, staff, registration = _pending()
    sent = []
    monkeypatch.setattr("apps.integrations.mail_outcome.send_now",
                        lambda values: sent.append(values["text_body"]) or {"sent": True, "reason": ""})
    actor = registration.member_id if creator == "member" else staff.pk
    monkeypatch.setattr("apps.events.orders_pay_link._added_by", lambda row: actor)
    pay_link(registration, actor=staff, send=True)
    assert words in sent[0]


def test_a_self_registration_is_read_from_the_audit_trail():
    _event, _staff, registration = _pending()
    assert _added_by(registration) == registration.member_id


def test_the_pay_link_route_is_throttled(monkeypatch):
    _event, staff, registration = _pending()
    monkeypatch.setattr(MailResendThrottle, "rate", "1/hour", raising=False)
    path = reverse("admin-event-registration-pay-link", kwargs={"pk": registration.pk})
    assert client_for(staff).post(path, {"send": False}, format="json").status_code == 200
    assert client_for(staff).post(path, {"send": False}, format="json").status_code == 429


def test_email_off_is_said():
    _event, staff, registration = _pending()
    _email_on(registration)
    uninstall_module(registration.event.makerspace, "email")
    assert pay_link(registration, actor=staff, send=True)[1] == {"sent": False, "reason": "email_off"}
    assert AuditLog.objects.get(action="event.pay_link_issued").meta["emailed"] is False


def test_a_resend_that_fails_leaves_the_waiting_mail_alone(monkeypatch):
    _event, _staff, registration = _pending()
    space = registration.event.makerspace
    waiting = EmailLog.objects.create(makerspace=space, to_email="a@example.test", event="ticket_pay_link",
                                      status="pending", source_metadata={"p2_direct": "ticket-pay-link:1:first"})

    def fail(**values):
        raise RuntimeError("queue is down")

    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", fail)
    result = send_now(dict(makerspace=space, to_email="a@example.test", subject="s", text_body="t", stream="events", feature="",
                           event="ticket_pay_link", audience="requester", persist_body=False, recipient_id=None,
                           source_kind="", source_id=None,
                           source_metadata={"p2_direct": "ticket-pay-link:1:second"}))
    assert result == {"sent": False, "reason": "failed"}
    waiting.refresh_from_db()
    assert waiting.status == "pending" and EmailLog.objects.filter(status="failed").count() == 1
