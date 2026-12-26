"""Opt-in camera-watch recording: a presigned upload, retention-limited, deleted with confirmation (M3).

Where the bytes live: the presign signs the STAGING key of ``adapter-recordings/<space>/<watch>`` (Hard Rule: the
final key is never client-writable) and nothing promotes it, because no route ever serves a recording back. The
staging key is therefore the recording's only home. Retention (``purge_recordings``) and the devices module purge
(``makerspaces.module_purge_collectors_devices.devices_private_keys``) still delete BOTH keys, every version.

Only ``video/webm`` and ``video/mp4`` are accepted, and the signed upload itself enforces ``RECORDING_MAX_BYTES``.
A watch is stamped ``recording_purged_at`` only after storage confirmed both keys are gone; a failure is logged and
the row stays due after a short backoff so other recordings can expire.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace_rows
from apps.devices.adapters.caps.media_stream import RECORDING
from apps.devices.models import AdapterArtifact, AdapterWatch
from apps.devices.services_adapter_cleanup import eligible_retries, record_delete_failure, retry_order
from apps.devices.services_adapter_core import AdapterError, audit_adapter, check
from apps.makerspaces import limits, storage_reservations
from apps.makerspaces.models_storage_reservations import StorageQuotaReservation

logger = logging.getLogger(__name__)
RECORDING_SWITCH = "machines.integrations.recording"
RECORDING_DAYS = 7
RECORDING_CONTENT_TYPES = frozenset({"video/webm", "video/mp4"})
RECORDING_MAX_BYTES = 512 * 1024 * 1024  # = the RECORDING schema's size_bytes cap, bound into the signed upload


def adapter_media_bytes(space):
    """Outstanding artifact and recording bytes, including authorized uploads."""
    artifacts = AdapterArtifact.objects.filter(makerspace=space).exclude(status=AdapterArtifact.Status.PURGED)
    recordings = AdapterWatch.objects.filter(makerspace=space, recording_purged_at__isnull=True)
    return (artifacts.aggregate(total=Sum("size_bytes"))["total"] or 0) + (
        recordings.aggregate(total=Sum("recording_size_bytes"))["total"] or 0
    )


def check_media_quota(space, size):
    from apps.managed_hosting.extra_quotas import check_scoped_quota, quota_limit

    if quota_limit(space, "adapter_media_bytes") is not None:
        check_scoped_quota(space, "adapter_media_bytes", adapter_media_bytes(space), adding=size)


def _presign(key, content_type, size, ttl):
    """Sign the staging key with the recording's own size cap (the evidence presign carries the photo cap)."""
    from botocore.exceptions import BotoCoreError, ClientError

    from apps.evidence import storage
    from apps.storage_capabilities import CapabilityError
    from apps.storage_capabilities.presigning import presign_upload
    try:
        return presign_upload(
            storage._public_client(), backend_client=storage._client(), bucket=settings.AWS_STORAGE_BUCKET_NAME,
            key=storage.staging_key(key), content_type=content_type, max_bytes=RECORDING_MAX_BYTES,
            ttl=ttl, requested=settings.STORAGE_PRESIGN_METHOD, exact_bytes=size)
    except (BotoCoreError, ClientError, CapabilityError) as exc:
        raise storage.StorageUnavailable from exc


def recording_upload(principal, watch_id, body):
    from apps.devices.services_adapter_media import _adapter_watch, _live
    from apps.evidence.storage import StorageUnavailable
    check(RECORDING, body, label="recording")
    content_type = str(body["content_type"]).strip().lower()
    if content_type not in RECORDING_CONTENT_TYPES:
        raise AdapterError("content_type_not_allowed", "A recording must be video/webm or video/mp4.")
    with transaction.atomic():
        watch = _adapter_watch(principal, watch_id, child=RECORDING_SWITCH)
        _live(watch)
        if not watch.record:
            raise PermissionDenied(gettext("Recording was not requested for this watch."))
        if watch.recording_key:
            raise AdapterError("recording_already_requested",
                               gettext("A recording was already requested for this watch."), status_code=409)
        size = body["size_bytes"]
        space = watch.makerspace
        limits.check_upload_headroom(space, size)
        check_media_quota(space, size)
        key = f"adapter-recordings/{space.pk}/{watch.pk}"
        retention = timedelta(days=RECORDING_DAYS)
        ttl = min(settings.EVIDENCE_URL_TTL_SECONDS, int(retention.total_seconds()))
        # Recording bytes stay on staging. Reserve them through retention, without
        # converting the reservation into a charge for a nonexistent final object.
        reservation = storage_reservations.reserve(
            space.pk, key, size, bucket=settings.AWS_STORAGE_BUCKET_NAME, staging_key=f"staging/{key}",
            ttl=int(retention.total_seconds()),
        )
        try:
            upload = _presign(key, content_type, size, ttl)
        except StorageUnavailable as exc:
            raise AdapterError("storage_unavailable", "Storage is unavailable; retry.", status_code=503) from exc
        watch.recording_key = key
        watch.recording_size_bytes = size
        watch.recording_expires_at = reservation.expires_at
        watch.save(update_fields=["recording_key", "recording_size_bytes", "recording_expires_at"])
        audit_adapter(space, watch.binding.device, "devices.adapter_watch_recording_stored",
                      meta={"watch_id": str(watch.pk), "size_bytes": size,
                            "expires_at": watch.recording_expires_at.isoformat()})
    return {"upload_url": upload["url"], "fields": upload.get("fields", {}), "object_key": key,
            "method": upload.get("method", "POST"), "headers": upload.get("headers", {}),
            "expires_at": int(watch.recording_expires_at.timestamp())}


def due_recordings(now):
    return AdapterWatch.objects.filter(recording_expires_at__lte=now, recording_purged_at__isnull=True).exclude(
        recording_key="")


def _purge_recording(watch, now):
    from apps.machines.service_storage import purge_upload

    with storage_reservations.object_operation(watch.recording_key, wait=False) as owned:
        if not owned:
            return 0
        if not due_recordings(now).filter(pk=watch.pk, recording_key=watch.recording_key).exists():
            return 0
        purge_upload(watch.recording_key)  # final AND staging, every version, confirmed
        with transaction.atomic():
            # Retention still expires bytes after module disable and archive. Serialize the DB writes against purge.
            list(lock_makerspace_rows((watch.makerspace_id,), role="write", no_key=True,
                                      archived_cleanup=(watch.makerspace_id,)))
            updated = due_recordings(now).filter(
                pk=watch.pk, makerspace_id=watch.makerspace_id, recording_key=watch.recording_key,
            ).update(recording_purged_at=now)
            if updated:
                StorageQuotaReservation.objects.filter(
                    makerspace_id=watch.makerspace_id, object_key=watch.recording_key, converted=False,
                ).update(released=True)
                audit.record(None, "devices.adapter_watch_recording_purged", makerspace=watch.makerspace,
                             target=watch.binding, meta={"watch_id": str(watch.pk)})
            return updated


def purge_recordings(now=None, space_id=None):
    """Defer provider failures so they cannot starve the rest of a tenant's recordings."""
    now = now or timezone.now()
    rows = due_recordings(now)
    if space_id is not None:
        rows = rows.filter(makerspace_id=space_id)
    ready = eligible_retries(rows, "recording_purge_attempted_at", now).order_by(*retry_order("recording_purge_attempted_at", "recording_expires_at"))
    done = 0
    for watch in ready[:200].iterator(chunk_size=200):
        try:
            done += _purge_recording(watch, now)
        except Exception:
            logger.warning("adapter_recording_purge_failed", extra={"watch_id": str(watch.pk)}, exc_info=True)
            record_delete_failure(rows, watch, field="recording_purge_attempted_at",
                                  action="devices.adapter_watch_recording_purge_failed", id_field="watch_id", now=now)
    return done
