"""A failed or slow task under the beat-less runner leaves a structured log line (no database)."""
import contextlib
import logging
from types import SimpleNamespace

from apps.operations import models_scheduling
from apps.operations.cloud_jobs import diagnostics
from apps.operations.management.commands import run_scheduled_tasks as runner

SECRET = "person@example.org"


class _Row:
    last_run_at = None
    last_error = ""

    def save(self, **_kwargs):
        pass


class _Manager:
    def select_for_update(self):
        return self

    def get_or_create(self, **_kwargs):
        return _Row(), False

    def get(self, **_kwargs):
        return _Row()


def _fail():
    raise ValueError(SECRET)


def test_failed_and_passed_tasks_are_logged_without_exception_text(monkeypatch, caplog):
    tasks = {"breaks": _fail, "works": lambda: None}
    monkeypatch.setattr(runner, "SCHEDULED_TASKS", tuple((name, name, 1) for name in tasks))
    monkeypatch.setattr(runner, "periodic_catalog", lambda: [SimpleNamespace(key=n, heavy=False) for n in tasks])
    monkeypatch.setattr(runner, "_import_task", tasks.__getitem__)
    monkeypatch.setattr(runner.transaction, "atomic", contextlib.nullcontext)
    monkeypatch.setattr(models_scheduling, "PeriodicTaskRun", SimpleNamespace(objects=_Manager()))
    monkeypatch.setattr(diagnostics, "scheduler_heartbeat", lambda *a: None)
    monkeypatch.setattr(diagnostics, "scheduler_completed", lambda **k: None)
    monkeypatch.setattr(runner.full_progress, "begin", lambda *a: None)
    monkeypatch.setattr(runner.full_progress, "end", lambda *a, **k: None)
    monkeypatch.setattr(runner, "require_success", lambda result: None)
    options = {"task": None, "dry_run": False, "batch_size": None, "lane": "all", "loop": False, "due_only": False}

    with caplog.at_level(logging.INFO, logger=runner.__name__):
        runner.Command()._run_pass(options, None)

    failed, ran = (next(r for r in caplog.records if r.msg == message)
                   for message in ("scheduled_task_failed", "scheduled_task_ran"))
    assert (failed.levelno, failed.task_name, failed.error_type) == (logging.ERROR, "breaks", "ValueError")
    assert "_fail" in failed.trace and "example.org" not in failed.trace
    assert (ran.task_name, ran.duration_ms >= 0, failed.duration_ms >= 0) == ("works", True, True)
