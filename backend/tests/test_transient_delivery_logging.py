"""The last failed attempt of a one-time message has its own log line to page on (no database)."""
import contextlib
import logging
from types import SimpleNamespace

from apps.integrations import dispatch, notification_cutover, tasks, tasks_transient, transient_mail
from apps.integrations import sms
from apps.integrations.models import EmailLog
from apps.tenant_migration import task_gate


def _no_database(monkeypatch):
    # The task base class reads the recovery and tenant gates before the body runs.
    monkeypatch.setattr(task_gate.TenantGateTask, "__call__", lambda self, *a, **k: self.run(*a, **k))
    monkeypatch.setattr(notification_cutover, "boundary", contextlib.nullcontext)
    monkeypatch.setattr(notification_cutover, "sending_allowed", lambda: True)
    monkeypatch.setattr(tasks_transient, "record_worker_heartbeat", lambda: None)


def test_email_that_exhausts_its_retries_is_logged_as_given_up(monkeypatch, caplog):
    _no_database(monkeypatch)
    log = SimpleNamespace(status=EmailLog.Status.FAILED, refresh_from_db=lambda: None)
    monkeypatch.setattr(transient_mail, "unseal", lambda sealed: {"to": "a", "subject": "b", "text": "c", "html": "d"})
    monkeypatch.setattr(tasks, "_claim_log", lambda log_id: log)
    monkeypatch.setattr(dispatch, "_deliver", lambda row: None)

    with caplog.at_level(logging.WARNING, logger=tasks_transient.__name__):
        tasks_transient.deliver_transient_email_task.apply(args=(7, "sealed"), retries=4).get(disable_sync_subtasks=False)

    gave_up = next(r for r in caplog.records if r.msg == "transient_email_gave_up")
    assert (gave_up.levelno, gave_up.email_log_id, gave_up.attempts) == (logging.ERROR, 7, 5)


def test_text_message_that_exhausts_its_retries_is_logged_as_given_up(monkeypatch, caplog):
    _no_database(monkeypatch)
    monkeypatch.setattr(transient_mail, "unseal", lambda sealed: {"to": "a", "body": "b"})
    monkeypatch.setattr(sms, "send_sms_now", lambda **kwargs: "failed")

    with caplog.at_level(logging.WARNING, logger=tasks_transient.__name__):
        tasks_transient.deliver_transient_sms_task.apply(args=("sealed",), retries=3).get(disable_sync_subtasks=False)

    gave_up = next(r for r in caplog.records if r.msg == "transient_sms_gave_up")
    assert (gave_up.levelno, gave_up.attempts) == (logging.ERROR, 4)
