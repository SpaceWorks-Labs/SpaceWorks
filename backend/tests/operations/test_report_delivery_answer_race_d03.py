"""D03 report delivery: a mail answer that lands while the run writes the row is not lost."""
from contextlib import nullcontext
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.core.lock_order import lock_makerspaces
from apps.integrations.models_email import EmailLog
from apps.operations import report_delivery_mail as mail
from apps.operations.models import ReportDelivery, ReportSchedule


def _row(error, status="failed"):
    return SimpleNamespace(pk=3, status=status, error=error, save=Mock(), schedule=SimpleNamespace(makerspace_id=1))


def _rows(monkeypatch, row):
    """A stand-in manager that records what the lock query filtered on."""
    query = Mock()
    for name in ("select_for_update", "select_related", "filter", "exclude"):
        getattr(query, name).return_value = query
    query.first.return_value = row
    monkeypatch.setattr(mail, "ReportDelivery", SimpleNamespace(objects=query))
    return query


def test_the_run_locks_the_delivery_before_it_reads_the_mail_logs(monkeypatch):
    steps = []
    query = _rows(monkeypatch, _row(mail.INTERRUPTED))
    query.first.side_effect = lambda: steps.append("lock")
    logs = Mock()
    logs.filter.return_value.values_list.side_effect = lambda *_a, **_kw: steps.append("logs") or ["sent"]
    monkeypatch.setattr(EmailLog, "objects", logs)
    monkeypatch.setattr(mail, "record_answer", Mock())
    mail.settle(_row(mail.INTERRUPTED), [], final=True)
    assert steps == ["lock", "logs"]


@pytest.mark.parametrize("error,settled", [(mail.INTERRUPTED, False), ("", True)])
def test_an_answer_locks_the_row_first_and_tests_interrupted_after(monkeypatch, error, settled):
    row = _row(error)
    query = _rows(monkeypatch, row)
    calls = Mock()
    monkeypatch.setattr(mail, "lock_makerspaces", Mock())
    monkeypatch.setattr(mail, "settle", calls)
    mail.finished.__wrapped__(SimpleNamespace(source_id=3, makerspace_id=1))
    assert not query.exclude.called  # a filtered lock query does not wait for the run's row
    query.filter.assert_called_once_with(pk=3, schedule__makerspace_id=1)
    assert calls.called is settled


@pytest.mark.parametrize("status,settled", [("waiting", True), ("sent", False)])
def test_the_sweep_settles_only_a_row_that_still_waits(monkeypatch, status, settled):
    calls, row = Mock(), _row("slack:off", status)
    monkeypatch.setattr(mail, "lock_makerspace_rows", lambda *_a, **_kw: [])
    monkeypatch.setattr(mail, "lock_delivery", lambda _pk, _space_id: row)
    monkeypatch.setattr(mail, "settle", calls)
    mail._settle_waiting.__wrapped__(3, 1)
    assert calls.call_args_list == ([((row, ["slack:off"]),)] if settled else [])


def test_the_scheduled_task_runs_the_sweep(monkeypatch):
    from apps.operations import report_export_jobs, tasks_report_schedules as tasks
    steps = []
    monkeypatch.setattr(mail, "settle_waiting_deliveries", lambda: steps.append("answers"))
    monkeypatch.setattr(report_export_jobs, "sweep_export_jobs", lambda _now: steps.append("exports"))
    monkeypatch.setattr(tasks, "run_report_schedules", lambda: steps.append("schedules") or nullcontext)
    tasks.run_report_schedules_task.run()
    assert steps == ["answers", "exports", "schedules"]


# --- PostgreSQL ---------------------------------------------------------------------------------------

def _waiting_world(status, error, log_status):
    from tests.return_helpers import make_member, make_space
    space = make_space("d03-report-answer")
    schedule = ReportSchedule.objects.create(
        makerspace=space, report_key="most-lent", format="csv", cadence="daily",
        created_by=make_member("d03-rm", space), next_run_at=timezone.now(), recipient_emails=["ops@example.test"])
    delivery = ReportDelivery.objects.create(schedule=schedule, status=status, error=error)
    log = EmailLog.objects.create(makerspace=space, to_email="ops@example.test", subject="Report",
                                  status=log_status, source_kind=mail.SOURCE, source_id=delivery.pk)
    return space, delivery, log


@pytest.mark.django_db(transaction=True)
def test_an_answer_that_lands_while_the_run_writes_is_recorded():
    space, delivery, log = _waiting_world("failed", mail.INTERRUPTED, "pending")
    read, release, answered = Event(), Event(), Event()

    def run():
        try:
            with transaction.atomic():
                lock_makerspaces((space.pk,), role="write")
                row = ReportDelivery.objects.select_related("schedule__makerspace").get(pk=delivery.pk)
                save = row.save

                def paused(**kwargs):  # the logs have been read
                    read.set()
                    assert release.wait(10)
                    save(**kwargs)

                row.save = paused
                mail.settle(row, [], final=True)
        finally:
            connection.close()

    def answer():
        try:
            mail.finished(EmailLog.objects.get(pk=log.pk))
        finally:
            connection.close()
            answered.set()

    running, answering = Thread(target=run), Thread(target=answer)
    running.start()
    assert read.wait(10)
    EmailLog.objects.filter(pk=log.pk).update(status="sent")
    answering.start()
    waited = not answered.wait(1)
    release.set()
    running.join(10)
    answering.join(10)
    delivery.refresh_from_db()
    assert waited and delivery.status == "sent"


@pytest.mark.django_db(transaction=True)
def test_a_row_already_stuck_in_waiting_is_settled_without_a_second_mail(monkeypatch):
    from django.core import mail as outbox
    from apps.audit.models import AuditLog
    _space, delivery, _log = _waiting_world("waiting", "", "sent")
    mail.settle_waiting_deliveries()
    mail.settle_waiting_deliveries()
    delivery.refresh_from_db()
    assert delivery.status == "sent" and not outbox.outbox
    assert AuditLog.objects.filter(action="report_schedule.delivered", meta__delivery_id=delivery.pk).count() == 1
