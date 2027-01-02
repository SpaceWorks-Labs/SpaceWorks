"""One space or row that fails never ends a periodic job for all the others, and the run still says it failed.

`keep_going` lets the loop go on and counts the failure. `fails_once`, around every task (`TenantGateTask`), ends the
run as failed after the last row, once, with a summary that names no person. The bounded chunks of the free profile
use `collect` and carry the count to their last chunk.
"""
import logging
import re
import traceback
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from celery.exceptions import SoftTimeLimitExceeded
from django.core.cache import cache
from rest_framework.exceptions import NotFound

from apps.storage_capabilities.budget import raise_if_fenced
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed

from .cloud_jobs.contracts import JobsUnavailable
from .cloud_jobs.outcomes import TaskReportedFailure

logger = logging.getLogger(__name__)
_collecting = ContextVar("sweep_failures", default=None)
ONCE_A = 24 * 3600
_SUMMARY = re.compile(r"^failed=(?P<count>\d+) job=(?P<job>\S+) first_error=(?P<error>\w+)$")


class SweepRunFailed(TaskReportedFailure):
    """The run went through all rows, and some of them failed. Its text is safe to store and to show."""


class SweepItemError(Exception):
    """The first failure of a run: where it happened and its type, never its text."""


@dataclass
class Failures:
    count: int = 0
    job: str = ""
    error: str = ""
    trace: object = None

    def add(self, job, exc):
        if not self.count:
            self.job, self.error, self.trace = job, type(exc).__name__, exc.__traceback__
        self.count += 1

    def resume(self, summary):
        """Go on counting from the earlier chunks of the same pass."""
        earlier = read_summary(summary)
        if earlier:
            self.count, self.job, self.error = int(earlier["count"]), earlier["job"], earlier["error"]

    @property
    def summary(self):
        return f"failed={self.count} job={self.job} first_error={self.error}" if self.count else ""

    def exception(self):
        failure = SweepRunFailed(self.summary)
        failure.__cause__ = SweepItemError(self.error).with_traceback(self.trace)
        return failure


def read_summary(text):
    """``{"count", "job", "error"}`` of a stored summary, or None for any other stored error."""
    found = _SUMMARY.match(text or "")
    return found.groupdict() if found else None


def stored_error(exc, default="TaskFailure"):
    """What may be kept of a failed run: our own summary, never the text of any other exception."""
    return str(exc)[:500] if isinstance(exc, SweepRunFailed) else default


def must_stop(exc):
    """A run that is out of time or was replaced ends at once."""
    raise_if_fenced(exc)
    return isinstance(exc, (SoftTimeLimitExceeded, JobsUnavailable))


def _closed_space(exc):
    """A space that was archived, paused or frozen since the job chose it refuses the write. That is no failure."""
    return isinstance(exc, SourceMigrationGateClosed) or (
        isinstance(exc, NotFound) and hasattr(exc, "admission_tenant_id"))


def note_failure(job, exc):
    """For a loop that handles and logs its own row error: count it too, so the run says it failed.

    The loop goes on as before. A space closed since the job chose it is no failure.
    """
    failures = _collecting.get()
    if failures is not None and not _closed_space(exc):
        failures.add(job, exc)


@contextmanager
def keep_going(job, *, closed_is_failure=False, **ids):
    """Log and count what failed inside and let the loop go on. A run that must stop still stops.

    ``closed_is_failure``: for work aimed at closed spaces, where a closed-space refusal is a fault.
    """
    try:
        yield
    except Exception as exc:
        if must_stop(exc):
            raise
        if _closed_space(exc) and not closed_is_failure:
            logger.info("sweep_item_skipped_closed_space", extra={"job": job, **ids})
            return
        # Frames only: an exception message can carry an address, a name or a provider's answer.
        logger.error("sweep_item_failed", extra={
            "job": job, "error_type": type(exc).__name__,
            "trace": "".join(traceback.format_tb(exc.__traceback__)), **ids})
        failures = _collecting.get()
        if failures is not None:
            failures.add(job, exc)


@contextmanager
def collect():
    """The failures of everything inside, also of the tasks it calls."""
    token = _collecting.set(Failures())
    try:
        yield _collecting.get()
    finally:
        _collecting.reset(token)


@contextmanager
def fails_once(*, raising=True):
    """End the run as failed after its last row when a row failed. Inside another run, that one says it."""
    if _collecting.get() is not None:
        yield
        return
    with collect() as failures:
        yield
    if failures.count:
        report(failures)
        if raising:
            raise failures.exception()


def report(failures):
    """Tell error tracking once a day for each job and error type, however often the job runs."""
    try:
        first = cache.add(f"operations:sweep-failed:{failures.job}:{failures.error}", 1, ONCE_A)
    except Exception:  # noqa: BLE001 - without a cache the stored error and its daily mail still tell it
        first = False
    logger.error("sweep_run_failed", exc_info=failures.exception() if first else None, extra={
        "job": failures.job, "failed": failures.count, "error_type": failures.error})
