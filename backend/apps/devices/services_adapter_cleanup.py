"""Shared retention backoff for adapter media and its named downloads."""
from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q

from apps.audit.services import record
from apps.core.lock_order import lock_makerspace_rows

PURGE_RETRY_DELAY = timedelta(hours=1)

ARTIFACT_EXTENSIONS = {
    "video/mp4": "mp4", "video/webm": "webm",
    "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
    "application/gzip": "gz", "application/zip": "zip", "text/plain": "txt",
    "audio/ogg": "ogg", "audio/webm": "webm", "audio/mpeg": "mp3", "audio/wav": "wav",
}


def artifact_filename(row):
    extension = ARTIFACT_EXTENSIONS.get(row.content_type, "bin")
    return f"{row.kind}-{row.pk}.{extension}"


def eligible_retries(rows, field, now):
    return rows.filter(Q(**{f"{field}__isnull": True}) | Q(**{f"{field}__lte": now - PURGE_RETRY_DELAY}))


def retry_order(field, expiry):
    """Never-tried rows first, then the longest waiting: a run is bounded, so failed rows must queue behind."""
    return (F(field).asc(nulls_first=True), expiry, "pk")


def record_delete_failure(rows, row, *, field, action, id_field, now):
    with transaction.atomic():
        list(lock_makerspace_rows((row.makerspace_id,), role="write", no_key=True,
                                  archived_cleanup=(row.makerspace_id,)))
        locked = rows.select_for_update().filter(pk=row.pk, makerspace_id=row.makerspace_id).first()
        if locked is None:
            return
        first = getattr(locked, field) is None
        setattr(locked, field, now)
        locked.save(update_fields=[field])
        if first:
            record(None, action, makerspace=locked.makerspace, target=locked.binding,
                   meta={id_field: str(locked.pk)})
