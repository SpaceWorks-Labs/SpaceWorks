"""Gauges an operator alerts on: scheduled tasks, the worker, the deployment backup and the broker.

Every label is a fixed vocabulary (task keys from the scheduler catalog), never tenant text.
"""
import logging

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

_broker_was_up = True


def broker_samples():
    """``(queue depth samples, broker up samples)``; both empty when there is no Redis broker to ask."""
    global _broker_was_up
    url = getattr(settings, "CELERY_BROKER_URL", "") or ""
    if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False) or not url.startswith(("redis://", "rediss://", "unix://")):
        return [], []
    import redis

    queue = getattr(settings, "CELERY_TASK_DEFAULT_QUEUE", None) or "celery"
    try:
        client = redis.Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1)
        depth = int(client.llen(queue))
    except Exception as exc:  # broker unreachable: say so in a gauge rather than fail the scrape
        # Once per outage, not once per scrape. The URL holds the broker password, so only the class.
        if _broker_was_up:
            logger.warning("metrics_broker_unreachable", extra={"error_type": type(exc).__name__})
        _broker_was_up = False
        return [], [({}, 0)]
    _broker_was_up = True
    return [({"queue": queue}, depth)], [({}, 1)]


def add_operational_gauges(out):
    _scheduled_tasks(out)
    _worker(out)
    _deployment_backup(out)


def _scheduled_tasks(out):
    from apps.operations.cloud_jobs.catalog import periodic_catalog
    from apps.operations.models_scheduling import PeriodicTaskRun

    known = {task.key for task in periodic_catalog()}
    rows = [row for row in PeriodicTaskRun.objects.order_by("name") if row.name in known]
    out.gauge(
        "spaceworks_scheduled_task_last_run_timestamp_seconds",
        "Unix time each scheduled task was last run.",
        [({"task": row.name}, int(row.last_run_at.timestamp())) for row in rows],
    )
    out.gauge(
        "spaceworks_scheduled_task_failing",
        "1 when the latest run of the scheduled task failed.",
        [({"task": row.name}, int(bool(row.last_error))) for row in rows],
    )


def _worker(out):
    from apps.integrations.worker_liveness import worker_liveness

    worker = worker_liveness()
    state, last_seen = worker["state"], worker["last_seen_at"]
    out.gauge(
        "spaceworks_worker_up",
        "1 when a Celery worker sent a heartbeat recently. Absent with no broker.",
        [({}, int(state == "live"))] if state in {"live", "stale", "never"} else [],
    )
    out.gauge(
        "spaceworks_worker_heartbeat_age_seconds",
        "Seconds since the last Celery worker heartbeat.",
        [({}, int((timezone.now() - last_seen).total_seconds()))] if last_seen else [],
    )


def _deployment_backup(out):
    from apps.operations.platform_signals import backup_snapshot

    backup = backup_snapshot()
    scope = {"scope": "deployment"}
    out.gauge(
        "spaceworks_backup_last_success_timestamp_seconds",
        "Unix time of the last successful deployment backup.",
        [(scope, int(backup["last_success_at"].timestamp()))] if backup["last_success_at"] else [],
    )
    out.gauge(
        "spaceworks_backup_failed",
        "1 when the latest deployment backup failed.",
        [(scope, int(backup["has_error"] or backup["status"] == "failed"))],
    )
