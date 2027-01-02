"""Record Celery's worker heartbeat independently of scheduling and task traffic."""

from datetime import timedelta
import logging
from time import monotonic

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone


KEY = "deployment:celery_worker_heartbeat"
STALE_AFTER = timedelta(minutes=2)
_next_record = 0.0
logger = logging.getLogger(__name__)


def record_heartbeat(**kwargs):
    global _next_record
    now = monotonic()
    if now < _next_record:
        return
    _next_record = now + 30
    try:
        cache.set(KEY, timezone.now(), timeout=None)
    except Exception:
        logger.warning("worker_heartbeat_write_failed", exc_info=True)


def worker_liveness():
    if settings.CELERY_TASK_ALWAYS_EAGER or not settings.CELERY_BROKER_URL:
        return {"state": "unconfigured", "last_seen_at": None}
    try:
        last_seen = cache.get(KEY)
    except Exception:
        return {"state": "unknown", "last_seen_at": None}
    if last_seen is None:
        return {"state": "never", "last_seen_at": None}
    return {"state": "stale" if last_seen < timezone.now() - STALE_AFTER else "live",
            "last_seen_at": last_seen}
