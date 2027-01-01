"""An error nobody expected in mail delivery is visible, and never strands a claimed row."""
import logging

import pytest
from celery.exceptions import Retry

from apps.integrations import delivery_sources, dispatch_delivery
from apps.integrations.dispatch_outbox import _create_email_log, _enqueue
from apps.integrations.models import EmailLog
from apps.integrations.tasks import deliver_email_task
from apps.makerspaces.models import Makerspace

pytestmark = pytest.mark.django_db


def _row(kind, subject="Platform email"):
    space = (Makerspace.objects.create(name="Unexpected", slug="unexpected",
                                       enabled_modules=["email", "notifications"]) if kind == "space" else None)
    return _create_email_log(makerspace=space, recipient_id=None, to_email="person@example.test", subject=subject,
                             text_body="text", html_body="", stream="account", event="e", audience="user",
                             connection_kind="platform")


def _logged(caplog, message):
    return [record for record in caplog.records if record.getMessage() == message and record.exc_info]


def _broken_preparation(monkeypatch, broken):
    real = delivery_sources.prepare

    def prepare(log):
        if log.pk in broken:
            raise AssertionError("person@example.test")
        return real(log)

    monkeypatch.setattr(delivery_sources, "prepare", prepare)


@pytest.mark.parametrize("kind", ["platform", "space"])
def test_unexpected_error_marks_the_claimed_row_failed_and_says_why(kind, monkeypatch, caplog, mailoutbox):
    broken, healthy = _row(kind), _row("platform")
    _broken_preparation(monkeypatch, {broken.pk})
    with caplog.at_level(logging.ERROR):
        with pytest.raises(Retry):  # the ordinary backoff of a failed send
            deliver_email_task.delay(broken.pk)
        deliver_email_task.delay(healthy.pk)
    broken.refresh_from_db()
    healthy.refresh_from_db()
    assert (broken.status, broken.error) == (EmailLog.Status.FAILED, "email_delivery_failed:AssertionError")
    assert broken.attempts >= 1
    assert healthy.status == EmailLog.Status.SENT and len(mailoutbox) == 1
    assert _logged(caplog, "email_delivery_unexpected")


def test_unclaimed_row_stays_pending_for_the_sweep(monkeypatch, caplog, mailoutbox):
    log = _row("platform")
    _broken_preparation(monkeypatch, {log.pk})
    with caplog.at_level(logging.ERROR), pytest.raises(AssertionError):
        dispatch_delivery._deliver(log)
    log.refresh_from_db()
    assert log.status == EmailLog.Status.PENDING and not mailoutbox
    assert _logged(caplog, "email_delivery_unexpected")


def test_row_handed_to_the_provider_is_never_marked_for_a_resend(monkeypatch, caplog, mailoutbox):
    log = _row("platform")
    real = dispatch_delivery.lease_save

    def lease_save(row, fields):
        if "sent_at" in fields:
            raise RuntimeError("database gone")
        real(row, fields)

    monkeypatch.setattr(dispatch_delivery, "lease_save", lease_save)
    with caplog.at_level(logging.ERROR), pytest.raises(RuntimeError):
        deliver_email_task.delay(log.pk)
    log.refresh_from_db()
    assert log.status == EmailLog.Status.SENDING and len(mailoutbox) == 1
    assert _logged(caplog, "email_delivery_unexpected")


def test_queueing_failure_is_logged_with_its_traceback(monkeypatch, caplog):
    log = _row("platform")

    def down(*args, **kwargs):
        raise ConnectionError("broker")

    monkeypatch.setattr(deliver_email_task, "delay", down)
    with caplog.at_level(logging.ERROR):
        _enqueue(log.pk)
    log.refresh_from_db()
    assert (log.status, log.error) == (EmailLog.Status.FAILED, "email_delivery_failed:ConnectionError")
    assert _logged(caplog, "email_enqueue_failed")
