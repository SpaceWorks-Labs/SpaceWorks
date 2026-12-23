"""Bounded retries for Lane D unpublished bytes retained after refusal."""
from apps.operations.cloud_jobs import bounded


from django.utils import timezone

from apps.backup import storage

from .models import TenantDumpCapture


def cleanup_refused_tenant_dump_artifacts(*, limit=100):
    limit = bounded.limit(limit)
    rows = tuple(
        TenantDumpCapture.objects.filter(
            status__in=(
                TenantDumpCapture.Status.REFUSED,
                TenantDumpCapture.Status.FAILED,
            ),
        )
        .exclude(unpublished_object_key="")
        .order_by("updated_at", "pk")
        .values_list("pk", "unpublished_object_key")[:limit]
    )
    removed = 0
    for capture_id, key in bounded.items(rows):
        capture = TenantDumpCapture.objects.filter(
            pk=capture_id,
            unpublished_object_key=key,
            status__in=(
                TenantDumpCapture.Status.REFUSED,
                TenantDumpCapture.Status.FAILED,
            ),
        )
        if not storage.delete_archive(key):
            # To the back of the queue: files that cannot be deleted must not hide the others.
            capture.update(updated_at=timezone.now())
            continue
        removed += capture.update(unpublished_object_key="", updated_at=timezone.now())
    return removed
