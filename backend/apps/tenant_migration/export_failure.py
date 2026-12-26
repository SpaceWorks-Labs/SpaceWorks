"""What a failed console export is recorded as, and who is told (review G2-15)."""
import logging
from datetime import datetime

from django.utils import timezone
from django.utils.translation import gettext

from apps.data_export.models import DataExportJob

logger = logging.getLogger(__name__)


def failure_of(job):
    """The code and text for a run that raised: running out of time is said as such."""
    deadline = getattr(job, "deadline_at", None)
    if isinstance(deadline, datetime) and deadline <= timezone.now():
        return DataExportJob.FailureCode.DEADLINE_EXCEEDED, gettext(
            "The export took longer than it may. Raise DATA_EXPORT_DEADLINE_SECONDS on the server and export again.")
    return DataExportJob.FailureCode.INTERNAL_ERROR, "The migration export failed unexpectedly."


def tell_export_failed(job_id):
    """Mail the platform admins about a move export that ended as failed; never raises."""
    try:
        job = DataExportJob.objects.select_related("makerspace").filter(
            pk=job_id, fidelity="PORTABLE", status=DataExportJob.Status.FAILED).first()
        if job is None:
            return
        from apps.backup.operator_notice import notify_superadmins

        values = {"name": job.makerspace.name, "reason": job.failure_detail}
        notify_superadmins(
            gettext("A space export failed: %(name)s") % values,
            gettext("The export of %(name)s for its move failed: %(reason)s Check the move page.") % values,
            event="tenant_migration_export_failed")
    except Exception:
        logger.warning("tenant_migration.export_failure_notice_failed", extra={"job_id": str(job_id)}, exc_info=True)
