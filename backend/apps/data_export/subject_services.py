"""Subject export job lifecycle; storage/quota/retention reuse tenant export seams."""

from django.utils.translation import gettext
import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, Throttled, ValidationError

from apps.accounts import rbac
from apps.audit import services as audit
from apps.makerspaces import limits
from apps.core.lock_order import lock_makerspace
from apps.makerspaces.guards import require_feature, require_module
from apps.makerspaces.own_data_access import own_data_membership
from apps.makerspaces.platform import feature_enabled
from apps.makerspaces.servability import servable_queryset

from . import services, storage
from .models import DataExportJob
from .subject_archive import build_subject_archive
from .subject_boundary import subject_boundary, subject_write

logger = logging.getLogger(__name__)
SUBJECT_FIDELITY = "SUBJECT"
SUBJECT_EXPORT_DAILY_ATTEMPTS = 3
RETRYABLE_FAILURES = (
    DataExportJob.FailureCode.INTERNAL_ERROR,
    DataExportJob.FailureCode.STORAGE_ERROR,
    DataExportJob.FailureCode.DEADLINE_EXCEEDED,
)


def own_jobs(user, makerspace_id):
    """The person's own files. They belong to the person, so an ended membership does not hide them (decision 2362)."""
    return servable_queryset(DataExportJob.objects.filter(
        makerspace_id=makerspace_id, requested_by=user, fidelity=SUBJECT_FIDELITY,
    ), relation="makerspace")


def subject_jobs(actor, user, makerspace_id):
    """One person's exports as staff with `manage_members` see them."""
    return rbac.scope_by_action(actor, rbac.Action.MANAGE_MEMBERS, DataExportJob.objects.all()).filter(
        makerspace_id=makerspace_id, requested_by=user, fidelity=SUBJECT_FIDELITY,
    )


def visible_own_jobs(user, space):
    """The person's exports; only the ones staff prepared where the space keeps the member's own export off."""
    jobs = own_jobs(user, space.pk)
    return jobs if feature_enabled(space, "membership.self_export") else jobs.filter(prepared_by_staff=True)


def require_subject_access(user, space, *, prepared_by_staff=False):
    """The person must be able to open the file: they are or were a member here (2362). Staff hand a walk-in theirs."""
    if prepared_by_staff and user.is_walk_in:
        return
    if not prepared_by_staff:
        require_feature(space, "membership.self_export")
    require_module(space, "member_accounts")
    if own_data_membership(user, space.pk) is None:
        raise ValidationError({"detail": gettext("This account is not and was not a member of this space.")})


def create_subject_export(user, makerspace, *, prepared_by=None, reason=""):
    """`prepared_by`: the staff member serving a request the person made outside the product (decision 2125)."""
    by_staff = prepared_by is not None
    with subject_write(makerspace.pk):
        locked = lock_makerspace(makerspace.pk, role="write", no_key=True)
        require_subject_access(user, locked, prepared_by_staff=by_staff)
        # The makerspace lock serializes admission, including retries after a platform failure.
        jobs = subject_jobs(prepared_by, user, locked.pk) if by_staff else own_jobs(user, locked.pk)
        recent = jobs.filter(created_at__gt=timezone.now() - timedelta(days=1))
        blocking = recent.exclude(status=DataExportJob.Status.FAILED, failure_code__in=RETRYABLE_FAILURES)
        if blocking.exists() or recent.count() >= SUBJECT_EXPORT_DAILY_ATTEMPTS:
            raise Throttled(wait=86400, detail=gettext("A personal export was already requested in the last day."))
        limits.check_quota(locked, "data_exports", adding=1)
        identifier = uuid.uuid4()
        job = DataExportJob.objects.create(
            id=identifier, makerspace=locked, requested_by=user,
            fidelity=SUBJECT_FIDELITY, prepared_by_staff=by_staff,
            object_key=f"data-exports/{locked.pk}/subjects/{identifier}.zip",
            expires_at=timezone.now() + timedelta(seconds=settings.DATA_EXPORT_RETENTION_SECONDS),
        )
        if by_staff:
            audit.record(prepared_by, "subject_export.prepared_by_staff", makerspace=locked, target=job,
                         meta={"reason": reason})
        else:
            audit.record(user, "subject_export.requested", makerspace=locked, target=job)
    return job


def run_subject_export(job_id):
    candidate = rbac.scope_for_scheduled_work(DataExportJob.objects.select_related("requested_by", "makerspace").filter(
        pk=job_id, fidelity=SUBJECT_FIDELITY, status=DataExportJob.Status.PENDING,
        expires_at__gt=timezone.now(),
    )).first()
    if candidate is None:
        return None
    jobs = rbac.scope_for_scheduled_work(
        DataExportJob.objects.filter(fidelity=SUBJECT_FIDELITY), makerspace_id=candidate.makerspace_id,
    )
    with subject_boundary(candidate.makerspace_id):
        job = services._claim_job(job_id, queryset=jobs)
        if job is None:
            return None
        tempdir = None
        try:
            # Recheck access at execution: the space's switches, and that the account can still open the file.
            # Leaving while it is queued does not stop it (decision 2362).
            require_subject_access(job.requested_by, job.makerspace, prepared_by_staff=job.prepared_by_staff)
            path, manifest, tempdir = build_subject_archive(job)
            storage.upload_archive(job.object_key, path)
            services._finalize_job(job.pk, manifest, path.stat().st_size, queryset=jobs)
            if job.prepared_by_staff:
                _tell_subject(job)
        except Exception as exc:
            # No row content, addresses or provider credentials in diagnostics.
            logger.warning("subject_export_failed", extra={
                "job_id": str(job.pk), "failure_type": type(exc).__name__,
            })
            code = DataExportJob.FailureCode.INTERNAL_ERROR
            if isinstance(exc, storage.ExportStorageError):
                code = DataExportJob.FailureCode.STORAGE_ERROR
            elif isinstance(exc, DjangoValidationError) or (
                isinstance(exc, ValidationError) and isinstance(exc.detail, dict) and "limit" in exc.detail
            ):
                code = DataExportJob.FailureCode.QUOTA_EXCEEDED
            elif isinstance(exc, services.ExportDeadlineExceeded):
                code = DataExportJob.FailureCode.DEADLINE_EXCEEDED
            if services._fail_job(job, code, "The personal export could not be completed.", queryset=jobs):
                record_failure(job, code)
        finally:
            if tempdir is not None:
                tempdir.cleanup()
    return rbac.scope_for_scheduled_work(
        DataExportJob.objects.all(), makerspace_id=candidate.makerspace_id,
    ).get(pk=job_id)


def record_failure(job, code):
    """The person is named as the actor only for an export they asked for themselves (persona-fx-setup-r3 F5)."""
    audit.record(None if job.prepared_by_staff else job.requested_by, "subject_export.failed",
                 makerspace=job.makerspace, target=job, meta={"failure_code": code})


def _tell_subject(job):
    """The person hears that the file is ready. A walk-in has no sign-in: staff hand the file over."""
    membership = own_data_membership(job.requested_by, job.makerspace_id)
    if membership is None or job.requested_by.is_walk_in:
        return
    from apps.makerspaces.notifications_l4 import notify_data_export_ready
    with subject_write(job.makerspace_id):
        notify_data_export_ready(membership, str(job.pk))


def signed_download(job, user, *, handed_over_by=None):
    """A short-lived link for the subject, or for the staff member handing a walk-in their own file."""
    with subject_write(job.makerspace_id):
        space = lock_makerspace(job.makerspace_id, role="write", no_key=True)
        if handed_over_by is None:
            require_subject_access(user, space, prepared_by_staff=job.prepared_by_staff)
            jobs = own_jobs(user, space.pk)
        else:
            if not user.is_walk_in or not job.prepared_by_staff:
                raise PermissionDenied(gettext("Only this person can download their file. It is in their own account."))
            jobs = subject_jobs(handed_over_by, user, space.pk)
        locked = jobs.select_for_update().get(pk=job.pk)
        now = timezone.now()
        if locked.status != DataExportJob.Status.AVAILABLE or locked.expires_at <= now:
            raise ValidationError({"detail": gettext("This export is not available for download.")})
        ttl = min(settings.DATA_EXPORT_DOWNLOAD_TTL_SECONDS,
                  max(1, int((locked.expires_at - now).total_seconds())))
        url = storage.signed_archive_url(locked.object_key, ttl)
        if handed_over_by is None:
            audit.record(user, "subject_export.download_url_issued", makerspace=locked.makerspace,
                         target=locked, meta={"expires_in_seconds": ttl})
        else:
            audit.record(handed_over_by, "subject_export.handed_over", makerspace=locked.makerspace,
                         target=locked, meta={"expires_in_seconds": ttl})
        return {"url": url, "expires_at": now + timedelta(seconds=ttl)}
