import pytest
from django.core.exceptions import ImproperlyConfigured

from config import settings_recovery
from config.settings_redis import celery_transport_settings

REDIS = "redis://redis:6379/0"
VISIBILITY_ENV = "CELERY_REDIS_VISIBILITY_TIMEOUT_SECONDS"


@pytest.fixture(autouse=True)
def worker_defaults(monkeypatch):
    for name in (
        VISIBILITY_ENV,
        "CELERY_WORKER_MAX_TASKS_PER_CHILD",
        "CELERY_WORKER_MAX_MEMORY_PER_CHILD",
        "CELERY_DATA_EXPORT_GRACE_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(settings_recovery, "DATA_EXPORT_DEADLINE_SECONDS", 900)


def test_redis_worker_defaults():
    config = celery_transport_settings(REDIS, REDIS, eager=False)
    assert config["CELERY_WORKER_MAX_TASKS_PER_CHILD"] == 100
    assert config["CELERY_WORKER_MAX_MEMORY_PER_CHILD"] == 262144
    assert config["CELERY_WORKER_PREFETCH_MULTIPLIER"] == 1
    assert config["CELERY_TASK_ANNOTATIONS"] == {
        "apps.data_export.tasks.run_data_export_task": {"soft_time_limit": 1200, "time_limit": 1260},
        "apps.data_export.subject_tasks.run_subject_export_task": {"soft_time_limit": 1200, "time_limit": 1260},
    }
    assert "CELERY_TASK_TIME_LIMIT" not in config
    assert config["CELERY_VISIBILITY_TIMEOUT"] == 21600


def test_longer_redis_window_reaches_broker_result_backend_and_app(monkeypatch):
    monkeypatch.setenv(VISIBILITY_ENV, "28800")
    config = celery_transport_settings(REDIS, REDIS, eager=False)
    assert config["CELERY_VISIBILITY_TIMEOUT"] == 28800
    assert config["CELERY_BROKER_TRANSPORT_OPTIONS"]["visibility_timeout"] == 28800
    assert config["CELERY_RESULT_BACKEND_TRANSPORT_OPTIONS"]["visibility_timeout"] == 28800


def test_window_follows_longer_export_deadline_and_rejects_shorter_override(monkeypatch):
    monkeypatch.setattr(settings_recovery, "DATA_EXPORT_DEADLINE_SECONDS", 21600)
    assert celery_transport_settings(REDIS, REDIS, eager=False)["CELERY_VISIBILITY_TIMEOUT"] == 22020
    monkeypatch.setenv(VISIBILITY_ENV, "22019")
    with pytest.raises(ImproperlyConfigured, match=rf"^{VISIBILITY_ENV} must be at least 22020 seconds\.$"):
        celery_transport_settings(REDIS, REDIS, eager=False)


def test_eager_and_brokerless_modes_keep_their_settings(monkeypatch):
    monkeypatch.setenv(VISIBILITY_ENV, "1")
    assert celery_transport_settings(REDIS, REDIS, eager=True) == {}
    assert celery_transport_settings("", "", eager=False) == {}
