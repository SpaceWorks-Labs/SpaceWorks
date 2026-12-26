"""Which staging failures pass by themselves: the parts are kept and the job runs again."""
import errno

from botocore.exceptions import BotoCoreError, ClientError
from django.core.exceptions import ValidationError
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError as DrfValidationError

from apps.audit import services as audit

from .import_disk import ImportDiskFullError
from .protocol_errors import TenantMigrationProtocolError


def passing_fault(exc, *, fetching):
    """(code, words) for a fault worth another run, None for one the archive will always give.

    `fetching` is the step that only brings the archive here: nothing has read it yet, so whatever is not a
    verdict on it is the server's or the storage's fault.
    """
    if isinstance(exc, ImportDiskFullError):
        return exc.code, str(exc)
    if isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT):
        return ImportDiskFullError.code, gettext(
            "The server ran out of disk space. The upload is kept; free up space and it is tried again.")
    verdict = (TenantMigrationProtocolError, ValidationError, DrfValidationError, ValueError)
    if isinstance(exc, (BotoCoreError, ClientError, ConnectionError, TimeoutError)) or (
            fetching and not isinstance(exc, verdict)):
        return "storage_unavailable", gettext(
            "File storage could not be reached. The upload is kept and it is tried again.")
    return None


def hold_for_retry(lease, job, actor, code, words):
    """The job stays pending, says why, and gives up its lease so the recovery sweep runs it again."""
    job.failure_code, job.failure_detail = code, words[:500]
    job.save(update_fields=("failure_code", "failure_detail", "updated_at"))
    audit.record(actor, "tenant_migration.import_staging_failed", target=job,
                 meta={"import_id": str(job.pk), "failure_code": code, "format_version": 1})
    lease.delete()
