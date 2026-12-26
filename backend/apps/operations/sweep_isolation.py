"""One space or row that fails never ends a periodic job for all the others."""
import logging
from contextlib import contextmanager

from celery.exceptions import SoftTimeLimitExceeded

from .cloud_jobs.contracts import JobsUnavailable

logger = logging.getLogger(__name__)


@contextmanager
def keep_going(job, **ids):
    """Log what failed inside and let the loop go on. A run that is out of time or lost its guard still stops."""
    try:
        yield
    except (SoftTimeLimitExceeded, JobsUnavailable):
        raise
    except Exception as exc:
        logger.error("sweep_item_failed", extra={"job": job, "error_type": type(exc).__name__, **ids})
