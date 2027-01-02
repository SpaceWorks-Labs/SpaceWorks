"""Prepare private report files off the request path, rechecking report authority."""
from contextlib import closing
from datetime import timedelta
from itertools import islice
import logging
from tempfile import TemporaryFile
from types import SimpleNamespace

from django.db import connection, transaction
from django.http import Http404
from django.utils import timezone
from django.utils.module_loading import import_string
from django.utils.translation import gettext
from rest_framework.exceptions import APIException, PermissionDenied

from apps.accounts.pii_presentation import require_pii_access
from apps.admin_api.permissions import active_user
from apps.audit.guarded_entries import EntrySession
from apps.audit.services import record
from apps.core.lock_order import lock_makerspace_rows, lock_makerspaces
from apps.evidence.storage import StorageUnavailable
from apps.managed_hosting.extra_quotas import check_extra_quota
from apps.makerspaces.guards import require_module_locked
from apps.makerspaces.servability import admit_superadmin, request_scope
from apps.payments.payout_session import full_session
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.gate_runtime import tenant_write
from config.locale_resolution import override_for

from . import reports
from .cloud_jobs import bounded, rotation
from .models_report_exports import ReportExportJob
from .models_report_schedules import ReportFileCleanup
from .report_definitions_machines import MACHINE_REPORT_KEYS
from .report_export_closed import behind_closed_gate, closed_expired_jobs, retire_closed_export
from .report_delivery_retention import queue_report_file, report_file_write
from .report_delivery_storage import CONTENT_TYPES, report_object_key, store_report_stream
from .report_export_authority import aggregate_context, disclosure_signature, require_job_session
from .report_exports import _csv_lines, write_xlsx
from .report_exports_provenance import actor_label, build_provenance, export_filters
from .report_request_contract import _export_format, _grain_param, _report_filters
from .report_subjects import authorize, require_report_action
from .sweep_isolation import keep_going
from .views_report_helpers import _date_range


logger = logging.getLogger(__name__)
ESTIMATE_LIMIT = 1000
RESULT_TTL = timedelta(hours=1)
# A late worker may still be unwinding an upload as the private result expires.
DELETE_GRACE = timedelta(minutes=20)
QUOTA = "report_exports_monthly"


class ReportExportConflict(APIException):
    status_code = 409

    def __init__(self, code, message):
        super().__init__({"code": code, "detail": message}, code)


def export_context(request, definition, space=None):
    fmt = _export_format(request, definition)
    if fmt == "pdf" and not definition.pdf_renderer_path:
        from rest_framework.exceptions import ValidationError
        raise ValidationError(gettext("PDF is unavailable for this report."))
    filters = _report_filters(request, definition.key)
    grain = _grain_param(request, definition)
    local_dates = filters.get("subject_kind") or definition.subject_kind or definition.key in MACHINE_REPORT_KEYS
    dates = _date_range(request, space if local_dates else None)
    from .report_request_contract import validate_report_window
    validate_report_window(dates, definition.key)
    if space is not None:
        require_report_action(request.user, definition, space.pk, filters)
        authorize(request.user, space, definition, filters)
    return fmt, filters, grain, dates


def estimate_rows(request, definition, space=None, *, platform_context=None):
    fmt, filters, grain, dates = export_context(request, definition, space)
    rows = reports.report_rows(definition.key, space.pk if space else None, actor=request.user, grain=grain,
                               report_filters=filters, date_range=dates, limit=ESTIMATE_LIMIT + 1,
                               platform_context=platform_context, stream=True, session=EntrySession(request))
    try:
        next(rows, None)  # header
        count = sum(1 for _ in islice(rows, ESTIMATE_LIMIT + 1))
    finally:
        rows.close()
    background_available = False
    if full_session(request) and fmt in CONTENT_TYPES:
        try:
            if space is not None:
                require_pii_access(request.user, space.pk)
            background_available = True
        except PermissionDenied:
            pass
    return {"row_count": min(count, ESTIMATE_LIMIT), "at_least": count > ESTIMATE_LIMIT,
            "background_available": background_available}


def job_parameters(request, space, definition):
    require_job_session(request)
    fmt, filters, grain, _ = export_context(request, definition, space)
    if space is not None:
        require_pii_access(request.user, space.pk)
    parameters = {**filters, "grain": grain, "format": fmt}
    parameters.update({key: request.query_params[key].strip() for key in ("start", "end")
                       if (request.query_params.get(key) or "").strip()})
    return parameters


def enqueue(request, space, definition):
    from .views_reports import _require_report_sources

    with tenant_write(space.pk) if space else transaction.atomic():
        if space is None:
            # Serialize the deployment queue cap and duplicate check for this owner.
            type(request.user).objects.select_for_update(no_key=True).get(pk=request.user.pk)
        else:
            space = require_module_locked(space.pk, "reports")
            _require_report_sources(space, definition)
            check_extra_quota(space, QUOTA)
        parameters = job_parameters(request, space, definition)
        fmt = parameters["format"]
        owned = ReportExportJob.objects.filter(makerspace=space, requested_by=request.user,
                                                status="queued", expires_at__gt=timezone.now())
        existing = owned.filter(report_key=definition.key, parameters=parameters).order_by("created_at").first()
        if existing is not None:
            return existing
        if owned.count() >= 3:
            raise ReportExportConflict("report_export_queue_full", gettext("Wait for an existing export to finish."))
        job = ReportExportJob.objects.create(
            makerspace=space, requested_by=request.user, report_key=definition.key, parameters=parameters,
            object_key=report_object_key(space.pk if space else None, definition.key, fmt),
            expires_at=timezone.now() + RESULT_TTL,
        )
        queue_report_file(space, job.object_key, job.expires_at + DELETE_GRACE)
        record(request.user, "report.export_queued", makerspace=space, target=job,
               meta={"report_key": definition.key, "format": fmt})
    return job


def _render(job):
    from .views_reports import _report_context_with_sources

    actor = job.requested_by
    if not active_user(actor):
        raise PermissionDenied()
    with request_scope():
        admit_superadmin(actor)
        request = SimpleNamespace(user=actor, query_params=job.parameters)
        space = platform_context = None
        if job.makerspace_id is None:
            definition, platform_context = aggregate_context(request, job.report_key)
        else:
            space, definition = _report_context_with_sources(request, job.makerspace_id, job.report_key, for_export=True)
            require_pii_access(actor, space.pk)
        fmt, filters, grain, dates = export_context(request, definition, space)
        job.disclosure_signature = disclosure_signature(actor, space, definition)
        with override_for(user=actor, makerspace=space):
            return _write_export(job, space, definition, fmt, filters, grain, dates, platform_context)


def _checked_rows(rows):
    for row in rows:
        bounded.check()
        yield row


def _write_export(job, space, definition, fmt, filters, grain, dates, platform_context):
    actor = job.requested_by
    rows = reports.report_rows(job.report_key, job.makerspace_id, date_range=dates, report_filters=filters,
                               grain=grain, actor=actor, platform_context=platform_context, stream=True,
                               session=EntrySession.browser())  # `require_job_session` asked when it was ordered
    provenance = build_provenance(job.report_key, version=definition.version, makerspace_id=job.makerspace_id,
                                  generated_by=actor_label(actor), timezone_name=space.timezone if space else None,
                                  filters=export_filters(
                                      date_range=dates, report_filters=filters, grain=grain,
                                      extra={"timezone": space.timezone} if space and filters.get("subject_kind") else None))
    with closing(rows), TemporaryFile() as spool:
        if fmt == "csv":
            for line in _csv_lines(_checked_rows(rows), provenance):
                spool.write(line.encode("utf-8"))
        elif fmt == "xlsx":
            write_xlsx(spool, _checked_rows(rows), provenance=provenance)
        else:
            import_string(definition.pdf_renderer_path)(
                _checked_rows(rows), provenance=provenance, title=definition.title, output=spool,
            )
        size = spool.tell()
        if job.expires_at <= timezone.now():
            raise ReportExportConflict("report_export_expired", gettext("This export has expired."))
        bounded.check()
        spool.seek(0)
        store_report_stream(job.object_key, spool, fmt)
    return size


def run_export_job(job_id):
    target = ReportExportJob.objects.filter(pk=job_id).values_list("makerspace_id").first()
    if target is None:
        return
    space_id, = target
    try:
        with report_file_write(space_id, "report_export"):
            _run_locked_export(job_id, space_id)
    except SourceMigrationGateClosed:
        return


def _claim_export(job_id):
    """One worker per job, with no row lock (decision 2219): the claim ends with its transaction,
    so a dead worker never leaves a job claimed."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))", [f"report_export:{job_id}"])
        return cursor.fetchone()[0]


def _run_locked_export(job_id, space_id):
    if not _claim_export(job_id):
        return
    queued = ReportExportJob.objects.filter(pk=job_id, makerspace_id=space_id, status="queued")
    job = queued.filter(expires_at__gt=timezone.now()).first()
    if job is None:
        return
    # The file is built and uploaded before any row is locked, so other writers of this space never wait for it.
    try:
        with transaction.atomic():
            job.size_bytes = _render(job)
    except (APIException, Http404, StorageUnavailable) as exc:
        job.failure_code = "storage_unavailable" if isinstance(exc, StorageUnavailable) else "report_unavailable"
    except Exception:
        logger.exception("report_export_failed", extra={"job_id": str(job.pk), "makerspace_id": space_id})
        job.failure_code = "report_export_failed"
    lock_makerspaces((space_id,), role="write")
    if not queued.select_for_update().filter(expires_at__gt=timezone.now()).exists():
        # Cancelled or expired while it was built: drop the upload now instead of at its cleanup date.
        ReportFileCleanup.objects.filter(object_key=job.object_key).update(next_attempt_at=timezone.now())
        return
    job.status = "failed" if job.failure_code else "ready"
    job.save(update_fields=["status", "size_bytes", "failure_code", "disclosure_signature"])
    record(None, "report.export_failed" if job.failure_code else "report.export_ready",
           makerspace=job.makerspace, target=job,
           meta={"report_key": job.report_key, "failure_code": job.failure_code})


def sweep_export_jobs(now):
    # In turn, both: the jobs of a frozen or moved space stay in the list and must not fill every run.
    jobs = ReportExportJob.objects.filter(status="queued", expires_at__gt=now)
    for job in bounded.page(rotation.turn(jobs.only("pk"), "queued-report-exports", 10), "queued-report-exports"):
        with keep_going("report_export", job_id=str(job.pk)):
            run_export_job(job.pk)
    expired = ReportExportJob.objects.filter(expires_at__lte=now).exclude(behind_closed_gate()).order_by("pk")
    page = rotation.turn(expired.only("pk", "makerspace"), "expired-report-exports", 100)
    for job in bounded.page(page, "expired-report-exports"):
        with keep_going("report_export_expiry", job_id=str(job.pk)), \
                report_file_write(job.makerspace_id, "report_delivery_retention"):
            owners = (job.makerspace_id,)  # an archived space owes the deletion too
            list(lock_makerspace_rows(owners, role="write", no_key=True, archived_cleanup=owners))
            locked = expired.select_for_update(skip_locked=True, of=("self",)).filter(pk=job.pk).first()
            if locked is not None:
                record(None, "report.export_expired", makerspace=locked.makerspace, target=locked)
                locked.delete()
    closed = rotation.turn(closed_expired_jobs(now).only("pk", "makerspace", "object_key"),
                           "closed-report-exports", 100)
    for job in bounded.page(closed, "closed-report-exports"):
        with keep_going("report_closed_export_expiry", job_id=str(job.pk)):
            retire_closed_export(job)
