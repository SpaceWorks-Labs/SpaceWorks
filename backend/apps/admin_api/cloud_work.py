"""Transactional bulk-import pages using the job's existing durable progress."""
import hashlib
import json

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.makerspaces.guards import SurfaceOff, require_module, require_module_locked
from apps.operations.cloud_jobs import bounded
from apps.operations.cloud_jobs.contracts import ChunkResult, GuardLost
from apps.tenant_migration.gate_runtime import fanout_tenant_write
from . import bulk_import, bulk_import_qr
from .bulk_import_preview import import_name_counts
from .bulk_import_rows import _default_mapping
from .models import BulkImportJob
from .tasks import _complete_job, _job_rows


def candidates():
    return BulkImportJob.objects.filter(Q(status="pending") |
        Q(status="running", result__cloud_checkpoint__state="ready"))


def chunk(context):
    context.check()
    job = candidates().select_related("actor", "makerspace").order_by("created_at", "pk").first()
    if job is None:
        return ChunkResult(True)
    from apps.accounts import rbac
    from apps.operations.cloud_jobs.authority import allowed
    if not allowed(job.actor, rbac.Action.EDIT_INVENTORY, job.makerspace_id):
        BulkImportJob.objects.filter(pk=job.pk, status=job.status).update(
            status="failed", error="Requester authority changed.", completed_at=timezone.now())
        from apps.operations.cloud_jobs.outcomes import TaskReportedFailure
        raise TaskReportedFailure()
    try:
        require_module(job.makerspace_id, "bulk_import")
    except SurfaceOff:
        _fail_disabled(job)
    rows = _job_rows(job)
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":"),
                                        allow_nan=False).encode()).hexdigest()
    context.check()
    counts = {"skipped": 0}
    page = None
    for makerspace_id in (job.makerspace_id,):  # exactly one tenant boundary per chunk
        with fanout_tenant_write(makerspace_id, operation="bulk_import", counts=counts) as allowed:
            if not allowed:
                continue
            try:
                with transaction.atomic(), bounded.scope(context):
                    maker = require_module_locked(makerspace_id, "bulk_import")
                    job = candidates().select_for_update().get(pk=job.pk)
                    previous = dict(job.result or {})
                    checkpoint = previous.pop("cloud_checkpoint", {})
                    if checkpoint.get("sha256", digest) != digest:
                        raise GuardLost("bulk_import_source_changed")
                    start = job.processed_rows
                    page = rows[start:start + min(context.limit, 25)]
                    mapping = job.mapping or _default_mapping(rows)
                    name_counts = import_name_counts(rows, mapping)
                    qr_duplicates = bulk_import_qr.duplicate_rows(rows, mapping)
                    context.check()
                    if job.mode == "apply" and qr_duplicates:
                        _finish_duplicate_apply(job, qr_duplicates, mapping, digest, len(rows))
                        return ChunkResult(False, processed=len(page))
                    result = (bulk_import.apply_import(job.actor, maker, page, mapping,
                                                      allow_partial=True, name_counts=name_counts)
                              if job.mode == "apply" else bulk_import.preview_import(
                                  maker, page, mapping, name_counts=name_counts,
                                  qr_duplicates=qr_duplicates, row_offset=start))
                    context.check()
                    for key in ("rows", "errors", "warnings"):
                        for item in result.get(key, []):
                            item["row"] += start
                        result[key] = previous.get(key, []) + result.get(key, [])
                    summary = result["summary"]
                    for key in summary:
                        summary[key] += previous.get("summary", {}).get(key, 0)
                    for key in ("created", "updated"):
                        result[key] = previous.get(key, 0) + result.get(key, 0)
                    job.processed_rows = start + len(page)
                    complete = job.processed_rows >= len(rows)
                    result["cloud_checkpoint"] = {"state": "complete" if complete else "ready", "sha256": digest}
                    result["valid"] = not result["errors"]
                    job.result, job.total_rows = result, len(rows)
                    job.status = "completed" if complete else "running"
                    job.created_count, job.updated_count = result["created"], result["updated"]
                    job.error_count, job.warning_count = len(result["errors"]), len(result["warnings"])
                    job.completed_at = timezone.now() if complete else None
                    job.save(update_fields=["result", "total_rows", "processed_rows", "status", "created_count",
                        "updated_count", "error_count", "warning_count", "completed_at", "updated_at"])
            except SurfaceOff as exc:
                if (exc.kind, exc.key) != ("module", "bulk_import"):
                    raise
                # Outside the page savepoint, so failure survives its rollback.
                _fail_disabled(job)
    if page is None:  # frozen tenant: no progress this chunk
        return ChunkResult(False)
    return ChunkResult(False, processed=len(page))


def _finish_duplicate_apply(job, duplicates, mapping, digest, total_rows):
    errors = [
        {"row": row, "code": "invalid_row", "errors": {
            bulk_import_qr.FIELD: bulk_import_qr.duplicate_message(
                (other for other in indices if other != row), sample_size=5),
        }}
        for indices in duplicates.values() for row in indices
    ]
    result = {
        "valid": False, "applied": False, "created": 0, "updated": 0,
        "mapping": mapping, "rows": [], "warnings": [], "errors": sorted(errors, key=lambda item: item["row"]),
        "summary": {"create": 0, "update": 0, "errors": len(errors), "warnings": 0, "total": total_rows},
        "cloud_checkpoint": {"state": "complete", "sha256": digest},
    }
    if job.status == BulkImportJob.Status.PENDING:
        job.status = BulkImportJob.Status.RUNNING
        job.save(update_fields=["status", "updated_at"])
    _complete_job(job, result, total_rows)


def _fail_disabled(job):
    from apps.operations.cloud_jobs.outcomes import TaskReportedFailure
    BulkImportJob.objects.filter(pk=job.pk, status__in=("pending", "running")).update(
        status="failed", error="Bulk import is switched off.", completed_at=timezone.now())
    raise TaskReportedFailure()
