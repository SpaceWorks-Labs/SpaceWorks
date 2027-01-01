"""A run whose rows failed goes through all of them and then ends as failed, once (no database)."""
import logging
import pickle
import time
from contextlib import nullcontext
from types import SimpleNamespace as Row

import pytest
from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded
from rest_framework.exceptions import NotFound

from apps.operations import sweep_isolation
from apps.operations.cloud_jobs import bounded, diagnostics
from apps.operations.cloud_jobs.contracts import ChunkContext, ChunkResult
from apps.operations.sweep_isolation import SweepRunFailed, collect, fails_once, keep_going, read_summary
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from config import celery_signals
from config.sentry_privacy import before_send

done = []


@shared_task(name="tests.sweep_run_fails_once")
def sweep(errors):
    for number, error in enumerate(errors):
        with keep_going("example.job", row_id=number):
            if error:
                raise error if isinstance(error, Exception) else ValueError()
            done.append(number)
    return {"processed": len(done)}


@pytest.fixture(autouse=True)
def free_of_infrastructure(monkeypatch, settings):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    settings.CELERY_TASK_ALWAYS_EAGER = True
    done.clear()
    told = set()
    monkeypatch.setattr(sweep_isolation, "cache", Row(
        add=lambda key, *args: key not in told and not told.add(key)))
    monkeypatch.setattr("apps.tenant_migration.task_gate._require_normal_recovery_mode", lambda: None)
    monkeypatch.setattr("apps.integrations.notification_cutover.boundary", nullcontext)
    monkeypatch.setattr("apps.tenant_migration.task_gate.unscoped_writer_shared_boundary", nullcontext)
    monkeypatch.setattr("apps.operations.cloud_runtime.check", lambda **kwargs: None)


def test_a_bad_row_leaves_the_good_one_done_and_fails_the_run_once():
    with pytest.raises(SweepRunFailed) as failed:
        sweep([ValueError("anna@example.org"), None, KeyError("private")])
    assert done == [1]
    assert str(failed.value) == "failed=2 job=example.job first_error=ValueError"
    assert read_summary(str(failed.value)) == {"count": "2", "job": "example.job", "error": "ValueError"}
    assert str(pickle.loads(pickle.dumps(failed.value))) == str(failed.value)


def test_a_run_without_failures_and_a_refusal_of_a_closed_space_succeed():
    archived = NotFound()
    archived.admission_tenant_id = 7
    assert sweep([None, archived, SourceMigrationGateClosed("moved"), None]) == {"processed": 2}


def test_a_missing_row_is_a_failure():
    with pytest.raises(SweepRunFailed):
        sweep([NotFound()])


def test_a_run_out_of_time_says_so():
    with pytest.raises(SoftTimeLimitExceeded):
        sweep([ValueError(), SoftTimeLimitExceeded()])


def test_a_job_run_inside_a_request_never_fails_the_request():
    assert sweep.delay(["fails", None]).successful()
    assert done == [1]


def test_a_job_inside_another_run_counts_there():
    with collect() as failures:
        sweep([ValueError()])
    assert failures.count == 1


def test_error_tracking_hears_it_once_a_day_with_the_place_and_without_the_text(caplog):
    address = "@".join(("anna", "example.org"))  # a traceback quotes the source line
    for _ in range(3):
        with pytest.raises(SweepRunFailed), fails_once():
            with keep_going("example.job"):
                raise ValueError(address)
    runs = [record for record in caplog.records if record.msg == "sweep_run_failed"]
    assert [bool(record.exc_info) for record in runs] == [True, False, False]
    assert {record.failed for record in runs} == {1}
    text = logging.Formatter().formatException(runs[0].exc_info)
    assert address not in caplog.text + text and "ValueError" in text
    from sentry_sdk.utils import event_from_exception
    event, hint = event_from_exception(runs[0].exc_info)
    assert len(before_send(event, {})["exception"]["values"]) == 2
    # Celery's own integration leaves an announced exception out, so the per-minute runs add no events.
    assert issubclass(SweepRunFailed, sweep.throws)


def test_without_a_cache_the_run_still_fails(monkeypatch):
    def down(*args):
        raise ConnectionError
    monkeypatch.setattr(sweep_isolation, "cache", Row(add=down))
    with pytest.raises(SweepRunFailed):
        sweep([ValueError()])


@pytest.fixture
def stored(monkeypatch):
    writes = []
    manager = Row(update_or_create=lambda **kwargs: writes.append(kwargs["defaults"]["last_error"]))
    monkeypatch.setattr("apps.operations.models_scheduling.PeriodicTaskRun", Row(objects=manager))
    monkeypatch.setattr(diagnostics, "cache", Row(set=lambda *args, **kwargs: None))
    return writes


def test_the_stored_error_is_the_summary_and_never_another_exceptions_text(stored):
    from apps.operations.cloud_jobs.catalog import periodic_catalog
    task = Row(name=next(t.path for t in periodic_catalog() if t.key == "return-reminders"), request=Row())
    with collect() as failures, keep_going("return_reminder"):
        raise ValueError("anna@example.org")
    for error, text in ((failures.exception(), failures.summary), (ValueError("anna@example.org"), "TaskFailure")):
        stored.clear()
        diagnostics.periodic_failure(sender=task, exception=error)
        celery_signals.record_scheduled_completion(task=task, state="FAILURE", retval=error)
        assert stored == [text, text]


def test_the_platform_check_says_how_many_failed():
    from apps.operations.platform_checks import scheduler_check
    row = {"name": "return-reminders", "status": "error"}
    known = scheduler_check([{**row, "failure": read_summary("failed=3 job=return_reminder first_error=KeyError")}], None)
    other = scheduler_check([{**row, "failure": None}], None)
    assert "Failed entries: 3 (return_reminder, KeyError)" in known[0]["message"]
    assert "latest execution failed" in other[0]["message"]


def _context(checkpoint):
    return ChunkContext(time.monotonic() + 60, lambda: None, checkpoint, "token", 1, limit=1)


def test_chunks_go_past_a_failed_row_and_only_the_last_one_fails(monkeypatch):
    monkeypatch.setattr("django.db.transaction.on_commit", lambda run, **_more: run())

    def work():
        for pk in bounded.page([1, 2], "rows"):
            with keep_going("example.job", row_id=pk):
                if pk == 1:
                    raise ValueError()
                done.append(pk)
    results, checkpoint = [], {}
    for _ in range(3):
        results.append(bounded.invoke(_context(checkpoint), work))
        checkpoint = results[-1].checkpoint
    assert done == [2]
    assert [(result.complete, result.failed) for result in results] == [(False, False), (False, False), (True, True)]
    assert results[-1].error == "failed=1 job=example.job first_error=ValueError"


def test_an_evidence_chunk_keeps_its_cursor_and_the_last_one_fails():
    from apps.operations.free_runtime import evidence_chunk
    cursors = []

    def callback(*, batch_size, cursor):
        cursors.append(cursor)
        if cursor is None:
            with keep_going("evidence_object_expiry"):
                raise ValueError()
        return {"next_cursor": {} if cursor else {"space": 5}, "deleted": 0}
    first = evidence_chunk(_context({}), callback)
    last = evidence_chunk(_context(first.checkpoint), callback)
    assert cursors == [None, {"space": 5}]
    assert (first.failed, last.failed, last.complete) == (False, True, True)


@pytest.mark.parametrize("result, soon", [
    (ChunkResult(True, failed=True, error="failed=1 job=a first_error=B"), False),
    (ChunkResult(False, {"next": 1}, failed=True), True)])
def test_a_finished_pass_waits_for_its_next_turn(monkeypatch, result, soon):
    from apps.operations.cloud_jobs import tick_service
    finished = {}
    monkeypatch.setattr(tick_service, "task_guard", lambda *args: nullcontext(object()))
    monkeypatch.setattr(tick_service, "chunk_for", lambda key: lambda context: result)
    monkeypatch.setattr(tick_service, "_fence", lambda *args: None)
    monkeypatch.setattr("apps.operations.cloud_jobs.deadline.total_deadline", nullcontext)
    monkeypatch.setattr(tick_service.journal, "claim", lambda *args, **_more: (Row(checkpoint={}, token=1, generation=1), ""))
    monkeypatch.setattr(tick_service.journal, "finish", lambda *args, **kwargs: finished.update(kwargs))
    task = Row(key="example", free_policy="", idempotent=True)
    assert tick_service._attempt(task, time.monotonic() + 60) == ("failed", "domain_job_failed")
    assert (finished["soon"], finished["error"]) == (soon, result.error)
