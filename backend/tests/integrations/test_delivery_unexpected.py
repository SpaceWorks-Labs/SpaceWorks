"""An error nobody expected in mail delivery is visible, and never strands a claimed row."""
import logging
from datetime import timedelta

import pytest
from celery.exceptions import Retry
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone

from apps.integrations import delivery_sources, dispatch_delivery, operation_failure_hooks
from apps.integrations.constants import ENVELOPE_DELIVERY_MAX_ATTEMPTS
from apps.integrations.dispatch_outbox import _create_email_log, _enqueue
from apps.integrations.mail_retry_policy import HANDED_OVER
from apps.integrations.models import EmailLog
from apps.integrations.operational_notice_settings import CAUSES
from apps.integrations.retry_offer import can_retry
from apps.integrations.services import EmailRetryError, retry_email_log
from apps.integrations.tasks import deliver_email_task
from apps.makerspaces.models import Makerspace
from apps.operations.cloud_jobs.reconciliation import _require_domain_reconciled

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
    assert (broken.status, broken.error) == (EmailLog.Status.FAILED, "email_delivery_unexpected:AssertionError")
    assert broken.attempts >= 1
    assert healthy.status == EmailLog.Status.SENT and len(mailoutbox) == 1
    assert _logged(caplog, "email_delivery_unexpected")


def _free_profile(monkeypatch):
    for module in ("budget_config", "outbox"):
        monkeypatch.setattr(f"apps.integrations.mail_providers.{module}.free_profile", lambda: True)


def test_free_profile_waits_before_it_tries_a_broken_row_again(monkeypatch):
    _free_profile(monkeypatch)
    log = _row("platform")
    _broken_preparation(monkeypatch, {log.pk})
    with pytest.raises(Retry):
        deliver_email_task.delay(log.pk)
    deliver_email_task.delay(log.pk)  # the next drain, at once
    log.refresh_from_db()
    assert (log.status, log.attempts, log.email_retryable) == (EmailLog.Status.FAILED, 1, True)
    assert log.email_retry_at > timezone.now()


def test_a_row_that_keeps_breaking_ends_as_failed_and_the_operator_is_told_once(monkeypatch):
    _free_profile(monkeypatch)
    told = []
    monkeypatch.setattr("apps.integrations.operation_failure_hooks.email", lambda log: told.append(log.pk))
    log = _row("platform")
    _broken_preparation(monkeypatch, {log.pk})
    for _ in range(ENVELOPE_DELIVERY_MAX_ATTEMPTS + 2):
        EmailLog.objects.filter(pk=log.pk).update(email_retry_at=None)  # the backoff has passed
        try:
            deliver_email_task.delay(log.pk)
        except Retry:
            pass
    log.refresh_from_db()
    assert (log.status, log.attempts) == (EmailLog.Status.FAILED, ENVELOPE_DELIVERY_MAX_ATTEMPTS)
    assert (log.email_retryable, log.email_retry_at) == (False, None)
    assert told == [log.pk]


@pytest.mark.parametrize("free", [False, True])
def test_a_person_can_try_an_ended_row_once_more(free, monkeypatch, django_capture_on_commit_callbacks):
    if free:
        _free_profile(monkeypatch)
    log = _row("platform")
    _broken_preparation(monkeypatch, {log.pk})
    EmailLog.objects.filter(pk=log.pk).update(
        status="failed", error="email_delivery_unexpected:AssertionError",
        attempts=ENVELOPE_DELIVERY_MAX_ATTEMPTS, email_retryable=False)
    log.refresh_from_db()
    deliver_email_task.delay(log.pk)  # no worker takes it by itself
    log.refresh_from_db()
    assert log.attempts == ENVELOPE_DELIVERY_MAX_ATTEMPTS
    queued = []
    monkeypatch.setattr("apps.integrations.services.enqueue_email", queued.append)
    with django_capture_on_commit_callbacks(execute=True):
        retry_email_log(None, log)
    assert queued == [log.pk]
    try:
        deliver_email_task.delay(log.pk)
    except Retry:
        pass
    deliver_email_task.delay(log.pk)  # the task's own retry takes nothing
    log.refresh_from_db()
    assert (log.status, log.attempts, log.email_retryable) == ("failed", ENVELOPE_DELIVERY_MAX_ATTEMPTS + 1, False)


def test_the_button_stays_shut_for_a_permanently_refused_address(monkeypatch):
    _free_profile(monkeypatch)
    log = _row("platform")
    EmailLog.objects.filter(pk=log.pk).update(
        status="failed", error="email_delivery_failed:SMTPRecipientsRefused", attempts=1, email_retryable=False)
    log.refresh_from_db()
    with pytest.raises(EmailRetryError):
        retry_email_log(None, log)


def test_unclaimed_row_stays_pending_for_the_sweep(monkeypatch, caplog, mailoutbox):
    log = _row("platform")
    _broken_preparation(monkeypatch, {log.pk})
    with caplog.at_level(logging.ERROR), pytest.raises(AssertionError):
        dispatch_delivery._deliver(log)
    log.refresh_from_db()
    assert log.status == EmailLog.Status.PENDING and not mailoutbox
    assert _logged(caplog, "email_delivery_unexpected")


def test_row_handed_to_the_provider_ends_failed_and_is_never_sent_again(monkeypatch, caplog, mailoutbox):
    told = []
    monkeypatch.setattr("apps.integrations.operation_failure_hooks.email", lambda row: told.append(row.pk))
    log = _row("platform")
    real = dispatch_delivery.lease_save

    def lease_save(row, fields):
        if "sent_at" in fields:
            raise RuntimeError("database gone")
        real(row, fields)

    monkeypatch.setattr(dispatch_delivery, "lease_save", lease_save)
    with caplog.at_level(logging.ERROR), pytest.raises(Retry):  # the task's retry finds nothing to claim
        deliver_email_task.delay(log.pk)
    log.refresh_from_db()
    assert (log.status, log.error, len(mailoutbox)) == (EmailLog.Status.FAILED, HANDED_OVER, 1)
    # Long after: neither the button nor a worker sends it a second time.
    EmailLog.objects.filter(pk=log.pk).update(updated_at=timezone.now() - timedelta(days=1))
    log.refresh_from_db()
    with pytest.raises(EmailRetryError):
        retry_email_log(None, log)
    deliver_email_task.delay(log.pk)
    assert len(mailoutbox) == 1 and told == [log.pk]
    _require_domain_reconciled()  # it no longer counts as a send in flight
    assert _logged(caplog, "email_delivery_unexpected")


def test_the_operator_is_told_when_the_first_failure_is_already_permanent(monkeypatch):
    _free_profile(monkeypatch)
    told = []
    monkeypatch.setattr("apps.integrations.operation_failure_hooks.email", lambda row: told.append(row.pk))

    def prepare(row):
        raise ImproperlyConfigured("settings")

    monkeypatch.setattr(delivery_sources, "prepare", prepare)
    log = _row("platform")
    with pytest.raises(Retry):
        deliver_email_task.delay(log.pk)
    log.refresh_from_db()
    assert (log.attempts, log.email_retryable, told) == (1, False, [log.pk])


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


def test_the_server_says_which_rows_offer_retry():
    def offered(**values):
        log = _row("platform")
        EmailLog.objects.filter(pk=log.pk).update(**values)
        log.refresh_from_db()
        return can_retry(log)

    old = timezone.now() - timedelta(days=1)
    assert offered(status="failed", error="email_delivery_unexpected:AssertionError")
    assert not offered(status="failed", error=HANDED_OVER, email_retryable=False)
    assert not offered(status="failed", error="e", source_kind="notification.envelope")
    assert not offered(status="failed", error="e", source_metadata={"quota_refusal": "email_daily_limit_reached"})
    assert not offered(status="failed", error="e", text_body="", html_body="")
    assert offered(status="pending", updated_at=old)
    assert not offered(status="pending")
    assert not offered(status="pending", error="deferred:quiet_hours", updated_at=old)
    assert not offered(status="sent")


def test_the_operator_message_for_a_handed_row_says_what_to_do(monkeypatch):
    sent = []
    monkeypatch.setattr("apps.integrations.operation_failure_hooks.safely", lambda **kwargs: sent.append(kwargs["cause"]))
    log = _row("platform")
    log.status, log.error = EmailLog.Status.FAILED, HANDED_OVER
    operation_failure_hooks.email(log)
    log.error = "email_delivery_failed:SMTPException"
    operation_failure_hooks.email(log)
    assert sent == ["mail_unconfirmed", ""]
    assert "Ask the person" in CAUSES["mail_unconfirmed"]
