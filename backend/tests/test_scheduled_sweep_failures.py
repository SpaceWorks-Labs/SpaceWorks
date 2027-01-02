"""A sweep that reports failures stays failed when both Celery completion signals have run (no database)."""
from types import SimpleNamespace

from apps.operations import models_scheduling
from apps.operations.cloud_jobs import diagnostics
from apps.operations.cloud_jobs.catalog import periodic_catalog
from config import celery_signals


def test_the_last_write_of_a_partly_failed_sweep_says_it_failed(monkeypatch, settings):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    writes = []
    manager = SimpleNamespace(update_or_create=lambda **kwargs: writes.append(kwargs["defaults"]["last_error"]))
    monkeypatch.setattr(models_scheduling, "PeriodicTaskRun", SimpleNamespace(objects=manager))
    monkeypatch.setattr(diagnostics, "cache", SimpleNamespace(set=lambda *a, **k: None))
    task = SimpleNamespace(name=next(t.path for t in periodic_catalog() if t.key == "reminder-sweep"),
                           request=SimpleNamespace())

    # The order Celery sends them in.
    diagnostics.periodic_success(sender=task, result={"failed": 1})
    celery_signals.record_scheduled_completion(task=task, state="SUCCESS", retval={"failed": 1})
    assert writes[-1] == "TaskFailure"
    celery_signals.record_scheduled_completion(task=task, state="SUCCESS", retval={"failed": 0})
    assert writes[-1] == ""
