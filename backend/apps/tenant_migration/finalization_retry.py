"""Keep a committed import resumable while storage or the database has a passing problem.

Once the tenant rows are committed, failing the job deletes its files and leaves a space nobody
can finish. A timeout or a 503 does not deserve that, so the job stays FINALIZING and the
recovery sweep runs it again. The list of transient errors is a whitelist: a checksum mismatch,
a missing object or a refused permission still fails at once. The number of passing problems is
bounded, because a server that never recovers must end in a state the operator can see.
"""

from contextlib import contextmanager
import logging

from botocore.exceptions import (
    ClientError,
    ConnectionError as BotoConnectionError,
    HTTPClientError,
    IncompleteReadError,
)
from botocore.parsers import ResponseParserError
from django.db import DatabaseError, InterfaceError, OperationalError, close_old_connections
from django.db.models import F
from django.utils import timezone

from apps.audit.anchors_object_io import TRANSIENT_CODES

from .insertion_errors import TenantInsertionError
from .models_import_job import TenantImportJob
from .object_storage import TenantObjectStorageError

# A failed copy keeps its 15-minute promotion lease, which spaces the attempts out: about 5 hours.
MAX_FINALIZATION_ATTEMPTS = 20

logger = logging.getLogger(__name__)


class ImportFinalizationDeferred(TenantInsertionError):
    """Storage or the database did not answer; the committed import stays resumable."""


def is_transient(error):
    """True only for a failure that the same call may not repeat a few minutes later."""
    if isinstance(error, (OperationalError, InterfaceError)):
        return True
    return isinstance(error, TenantObjectStorageError) and _is_transient_storage(error.__cause__)


def _is_transient_storage(cause):
    if isinstance(cause, ClientError):
        status = cause.response.get("ResponseMetadata", {}).get("HTTPStatusCode") or 0
        code = str(cause.response.get("Error", {}).get("Code", ""))
        return code in TRANSIENT_CODES or status in {408, 429} or status >= 500
    return isinstance(cause, (
        BotoConnectionError, HTTPClientError, IncompleteReadError, ResponseParserError,
        ConnectionError, TimeoutError,
    ))


@contextmanager
def resumable_finalization(job_id):
    """Turn a transient failure into ImportFinalizationDeferred while attempts remain."""
    try:
        yield
    except Exception as error:
        if not is_transient(error) or not _count_attempt(job_id):
            raise
        logger.warning(
            "tenant_import_finalization_deferred",
            extra={"job_id": str(job_id), "error_type": type(error).__name__},
        )
        raise ImportFinalizationDeferred(
            "Storage or the database did not answer. The import resumes by itself."
        ) from error


def _count_attempt(job_id):
    """Spend one attempt. False when none is left or the job is no longer finalizing."""
    close_old_connections()
    try:
        return TenantImportJob.objects.filter(
            pk=job_id, status=TenantImportJob.Status.FINALIZING,
            finalization_attempts__lt=MAX_FINALIZATION_ATTEMPTS,
        ).update(finalization_attempts=F("finalization_attempts") + 1, updated_at=timezone.now()) == 1
    except DatabaseError:
        # The database itself is away: nothing can be counted, and nothing could be failed either.
        return True
