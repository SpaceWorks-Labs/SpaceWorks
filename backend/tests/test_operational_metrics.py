"""The signals an operator alerts on are exported; a dead broker is a 0, not a missing series."""
import logging
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.operations import metrics_ops, platform_signals
from apps.operations.views_metrics import _Exposition


def test_an_unreachable_broker_reports_down_and_logs_once(settings, caplog, monkeypatch):
    settings.CELERY_TASK_ALWAYS_EAGER = False
    settings.CELERY_BROKER_URL = "redis://:hunter2@127.0.0.1:1/0"  # nothing listens on port 1
    monkeypatch.setattr(metrics_ops, "_broker_was_up", True)
    with caplog.at_level(logging.WARNING, logger=metrics_ops.__name__):
        for _ in range(2):
            assert metrics_ops.broker_samples() == ([], [({}, 0)])
    records = [r for r in caplog.records if r.msg == "metrics_broker_unreachable"]
    assert len(records) == 1 and "hunter2" not in str(records[0].__dict__)


def test_no_broker_series_without_a_redis_broker(settings):
    settings.CELERY_TASK_ALWAYS_EAGER = True
    assert metrics_ops.broker_samples() == ([], [])


def test_worker_and_backup_series(monkeypatch):
    from apps.integrations import worker_liveness

    seen = timezone.now() - timedelta(minutes=10)
    monkeypatch.setattr(worker_liveness, "worker_liveness", lambda: {"state": "stale", "last_seen_at": seen})
    monkeypatch.setattr(platform_signals, "backup_snapshot",
                        lambda: {"last_success_at": seen, "has_error": False, "status": "failed", "automatic_enabled": True})
    out = _Exposition()
    metrics_ops._worker(out)
    metrics_ops._deployment_backup(out)
    body = out.render()
    assert "spaceworks_worker_up 0" in body
    assert "spaceworks_worker_heartbeat_age_seconds 6" in body
    assert f'spaceworks_backup_last_success_timestamp_seconds{{scope="deployment"}} {int(seen.timestamp())}' in body
    assert 'spaceworks_backup_failed{scope="deployment"} 1' in body


def test_a_backup_that_never_ran_is_a_zero_and_managed_mode_has_no_series(settings, monkeypatch):
    monkeypatch.setattr(platform_signals, "backup_snapshot",
                        lambda: {"last_success_at": None, "has_error": False, "status": "never", "automatic_enabled": True})
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    out = _Exposition()
    metrics_ops._deployment_backup(out)
    assert 'spaceworks_backup_last_success_timestamp_seconds{scope="deployment"} 0' in out.render()
    assert 'spaceworks_backup_automatic_enabled{scope="deployment"} 1' in out.render()
    settings.SPACEWORKS_DEPLOYMENT_MODE = "managed"
    out = _Exposition()
    metrics_ops._deployment_backup(out)
    assert out.render().strip() == ""


def test_a_task_never_run_counts_from_when_it_was_first_scheduled_not_from_zero(monkeypatch):
    from apps.operations import first_seen as first_seen_module, models_scheduling

    monkeypatch.setattr(models_scheduling, "PeriodicTaskRun",
                        SimpleNamespace(objects=SimpleNamespace(order_by=lambda *a: [])))
    scheduled = {}
    monkeypatch.setattr(first_seen_module, "first_seen",
                        lambda keys: {key: scheduled["at"] for key in keys})

    def overdue(age):
        scheduled["at"] = timezone.now() - age
        out = _Exposition()
        metrics_ops._scheduled_tasks(out)
        series = dict(line.rsplit(" ", 1) for line in out.render().splitlines() if not line.startswith("#"))
        last = series['spaceworks_scheduled_task_last_run_timestamp_seconds{task="reminder-sweep"}']
        interval = series['spaceworks_scheduled_task_interval_seconds{task="reminder-sweep"}']
        return timezone.now().timestamp() - float(last) > 3 * float(interval)

    assert not overdue(timedelta(seconds=1))
    assert overdue(timedelta(minutes=16))


@pytest.mark.django_db
def test_the_first_sighting_is_stamped_once():
    from apps.operations.first_seen import first_seen

    started = timezone.now() - timedelta(days=1)
    assert first_seen(["reminder-sweep"], now=started)["reminder-sweep"] == started
    assert first_seen(["reminder-sweep"])["reminder-sweep"] == started


@pytest.mark.django_db
def test_scheduled_task_series_use_only_catalog_keys():
    from apps.operations.models_scheduling import PeriodicTaskRun

    PeriodicTaskRun.objects.create(name="reminder-sweep", last_error="TaskFailure")
    PeriodicTaskRun.objects.create(name="not-a-catalog-key")
    out = _Exposition()
    metrics_ops.add_operational_gauges(out)
    body = out.render()
    assert 'spaceworks_scheduled_task_failing{task="reminder-sweep"} 1' in body
    assert 'spaceworks_scheduled_task_last_run_timestamp_seconds{task="reminder-sweep"}' in body
    assert "not-a-catalog-key" not in body
