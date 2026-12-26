"""Private, staged adapter artifacts; durable admission, completion and confirmed retention deletion."""
import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.core.lock_order import makerspace_write_boundary
from apps.devices.adapter_access import (ARTIFACTS_SWITCH, AUDIO_RECORDING_SWITCH, DIAGNOSTICS_SWITCH, adapter_device,
                                         admit_keyed_report_binding, locked_report_binding, require_adapters)
from apps.devices.adapters.caps.artifact_upload import KINDS, LIMITS, REQUEST
from apps.devices.input_safety import decimal_query_value
from apps.devices.member_scope import narrow_artifacts
from apps.devices.models import AdapterArtifact
from apps.devices.report_replay import validation_before_lookup
from apps.devices.services_adapter_artifact_admission import (
    _upload_intent, _validate_links, admit_fresh_upload, upload_intent_matches, upload_receipt, validate_upload_format,
)
from apps.devices.services_adapter_core import AdapterError, audit_adapter, check, check_storable
from apps.devices.services_adapter_cleanup import eligible_retries, record_delete_failure, retry_order
from apps.devices.services_locks import lock_tenant
from apps.makerspaces import limits, storage_reservations as reservations
from apps.makerspaces.storage_reservation_cleanup import purge_artifact as _purge_one

PENDING_HOURS = 2
OWNER_KINDS = ("thumbnail", "preview", "timelapse", "failure_snapshot")
logger = logging.getLogger(__name__)

def retention_days(kind):
    override = getattr(settings, "ADAPTER_ARTIFACT_RETENTION_DAYS", {}) or {}
    return int(override.get(kind, LIMITS[kind][1]))

def _kind_gate(makerspace_id, kind):
    require_adapters(makerspace_id, ARTIFACTS_SWITCH)
    if kind == "audio_recording":
        require_adapters(makerspace_id, AUDIO_RECORDING_SWITCH)
    if kind == "log_bundle":
        require_adapters(makerspace_id, DIAGNOSTICS_SWITCH)

def _upload(row, *, replay=False):
    from apps.evidence.storage import StorageUnavailable
    from apps.machines.service_storage import presigned_upload
    try:
        upload = presigned_upload(row.object_key, row.content_type, LIMITS[row.kind][0], exact_bytes=row.size_bytes,
                                  **({"artifact_replay": row} if replay else {}))
    except StorageUnavailable as exc:
        raise AdapterError("storage_unavailable", "Storage is unavailable; retry.", status_code=503) from exc
    return {"artifact_id": str(row.pk), "object_key": row.object_key, "upload": upload,
            "expires_at": int(row.expires_at.timestamp())}

def request_upload(principal, body):
    check_storable(REQUEST, body, label="artifact request")
    kind = body.get("kind") if isinstance(body, dict) else None

    def validate():
        check(REQUEST, body, label="artifact request")
        validate_upload_format(body)

    now = timezone.now()
    with transaction.atomic(), validation_before_lookup(validate) as require_valid:
        device = adapter_device(principal, lock=True, child=ARTIFACTS_SWITCH)
        _kind_gate(device.makerspace_id, kind)
        binding = admit_keyed_report_binding(device, "artifact.upload", body, REQUEST, label="artifact request")
        existing = AdapterArtifact.objects.select_for_update().filter(
            makerspace_id=device.makerspace_id, binding=binding, operation_id=body["operation_id"]).first()
        receipt = upload_receipt(device, binding, existing) if existing is not None else None
        if receipt is not None:
            try:
                _kind_gate(device.makerspace_id, existing.kind)
            except NotFound:
                receipt = None
        if receipt is None:
            require_valid()
            return _new_upload(device, binding, body, now, reserved=existing is not None)
        if not upload_intent_matches(existing, receipt, body):
            raise AdapterError("operation_conflict", gettext("This operation ID was already used."), status_code=409)
        if existing.status != AdapterArtifact.Status.PENDING:
            return {"artifact_id": str(existing.pk), "status": existing.status, "duplicate": True}
        replay = existing
    # Obtain the object fence BEFORE any tenant lock; a crashed claim is now recoverable.
    from apps.evidence.storage import StorageUnavailable
    try:
        with reservations.object_operation(replay.object_key):
            with transaction.atomic():
                row, _device = _completion_row(principal, replay.pk, replay.object_key)
                if row.status == "ready":
                    return {"artifact_id": str(row.pk), "status": row.status, "duplicate": True}
                return {**_upload(row, replay=True), "duplicate": True}
    except StorageUnavailable as exc:
        raise AdapterError("storage_unavailable", "Storage is unavailable; retry.", status_code=503) from exc

def _new_upload(device, binding, body, now, *, reserved=False):
    kind = body["kind"]
    makerspace = lock_tenant(device.makerspace_id)
    admit_fresh_upload(makerspace, device, binding, body)
    if reserved:
        raise NotFound()
    row = AdapterArtifact.objects.create(
        makerspace=makerspace, binding=binding, operation_id=body["operation_id"], kind=kind,
        content_type=body["content_type"], size_bytes=body["size_bytes"],
        object_key=f"adapter-artifacts/{makerspace.pk}/{binding.pk}/{uuid.uuid4().hex}",
        service_request_id=body.get("service_request_id"), session_id=body.get("session_id"),
        command_id=body.get("command_id"), expires_at=now + timedelta(days=retention_days(kind)),
        captured_at=now)
    audit_adapter(makerspace, device, "devices.adapter_artifact_requested", meta={
        "binding_id": str(binding.pk), "artifact_id": str(row.pk), "kind": kind, "size_bytes": row.size_bytes,
        "key_version": device.key_version, "intent_sha256": _upload_intent(body), "outcome": row.status})
    return _upload(row)

def _completion_row(principal, pk, key=None):
    device = adapter_device(principal, lock=True, child=ARTIFACTS_SWITCH)
    rows = AdapterArtifact.objects.select_for_update().filter(
        pk=pk, makerspace_id=device.makerspace_id, binding__device=device)
    row = (rows.filter(object_key=key) if key is not None else rows).first()
    if row is None:
        raise NotFound()
    binding = locked_report_binding(device, "artifact.upload", binding_id=row.binding_id)
    if upload_receipt(device, binding, row) is None:
        raise NotFound()
    _kind_gate(device.makerspace_id, row.kind)
    if row.status != "ready":
        if row.status != "pending" or row.expires_at <= timezone.now():
            raise AdapterError("artifact_expired", "This artifact is no longer available.", status_code=410)
        _validate_links(device, binding, {"kind": row.kind, "command_id": row.command_id,
            "service_request_id": row.service_request_id}, row.pk)
    return row, device

def complete(principal, artifact_id):
    from apps.evidence.storage import StorageUnavailable
    try:
        return _complete(principal, artifact_id)
    except StorageUnavailable as exc:
        raise AdapterError("storage_unavailable", "Storage is unavailable; retry.", status_code=503) from exc

def _complete(principal, artifact_id):
    from apps.evidence.storage import StorageUnavailable
    from apps.machines import service_storage
    from apps.makerspaces.storage_reservation_cleanup import release_artifact_claim
    # Admit the caller before opening the object fence, then recheck while fenced.
    with transaction.atomic():
        row, _device = _completion_row(principal, artifact_id)
    with reservations.object_operation(row.object_key):
        with transaction.atomic():
            row, device = _completion_row(principal, row.pk, row.object_key)
            if row.status == "ready":
                return {"artifact_id": str(row.pk), "status": row.status}
            receipt, version = reservations.completion_claim(device.makerspace, row)
            identity = (row.binding_id, row.kind, row.content_type, row.size_bytes)
        try:
            size = service_storage.finalize_upload(row.object_key, LIMITS[row.kind][0])
            if size is None:
                raise AdapterError("upload_missing", "The file has not been uploaded yet.", status_code=409)
            if not 1 <= size <= LIMITS[row.kind][0] or size != row.size_bytes:
                raise AdapterError("artifact_too_large", "The uploaded file is too large.", status_code=413)
            with transaction.atomic():
                row, device = _completion_row(principal, row.pk, row.object_key)
                if (row.binding_id, row.kind, row.content_type, row.size_bytes) != identity:
                    raise StorageUnavailable
                claimed = reservations.claimed_receipt(receipt, version)
                if (row.status != "pending" or claimed is None or claimed.released
                        or claimed.converted or claimed.size_bytes != size):
                    raise StorageUnavailable
                claimed.cleaning = False
                claimed.save(update_fields=["cleaning"])
                limits.charge_upload(device.makerspace, size, object_key=row.object_key)
                AdapterArtifact.objects.filter(pk=row.pk).update(status="ready", completed_at=timezone.now())
                audit_adapter(device.makerspace, device, "devices.adapter_artifact_stored", meta={
                    "binding_id": str(row.binding_id), "artifact_id": str(row.pk), "kind": row.kind, "size_bytes": size})
        finally:
            # Still fenced: only this exact, nonterminal claim may be cleared.
            release_artifact_claim(row, receipt, version)
    return {"artifact_id": str(row.pk), "status": "ready"}

def serialize(row):
    return {"id": str(row.pk), "binding_id": str(row.binding_id), "kind": row.kind, "content_type": row.content_type,
            "size_bytes": row.size_bytes, "status": row.status, "service_request_id": row.service_request_id,
            "session_id": row.session_id, "created_at": row.created_at, "expires_at": row.expires_at}

def _hide_unswitched(queryset, makerspace_id):
    """Kinds whose child switch is off are not listed (audio and bundles have their own switches)."""
    from apps.devices.adapter_access import adapters_enabled
    if not adapters_enabled(makerspace_id, AUDIO_RECORDING_SWITCH):
        queryset = queryset.exclude(kind="audio_recording")
    if not adapters_enabled(makerspace_id, DIAGNOSTICS_SWITCH):
        queryset = queryset.exclude(kind="log_bundle")
    return queryset

def staff_list(actor, binding, params):
    from apps.devices.adapter_access import scoped_binding
    binding = scoped_binding(actor, binding, child=ARTIFACTS_SWITCH)
    queryset = _hide_unswitched(AdapterArtifact.objects.filter(binding=binding).exclude(
        status=AdapterArtifact.Status.PENDING), binding.makerspace_id)
    queryset = narrow_artifacts(queryset, actor, binding.makerspace_id)
    if params.get("kind") in KINDS:
        queryset = queryset.filter(kind=params["kind"])
    request_id = decimal_query_value(params.get("service_request_id"))
    if request_id is not None:
        queryset = queryset.filter(service_request_id=request_id)
    return queryset

def _signed(row):
    from apps.evidence.storage import StorageUnavailable
    from apps.machines.service_storage import presigned_download_url
    from apps.devices.services_adapter_cleanup import artifact_filename
    try:
        url = presigned_download_url(row.object_key, row.content_type, filename=artifact_filename(row))
        return {"url": url, "content_type": row.content_type, "kind": row.kind}
    except StorageUnavailable as exc:
        raise AdapterError("storage_unavailable", "Storage is unavailable; retry.", status_code=503) from exc

def staff_url(actor, artifact_id):
    from apps.devices.adapter_access import scoped_binding
    row = AdapterArtifact.objects.select_related("binding").filter(pk=artifact_id).first()
    if row is None:
        raise NotFound()
    scoped_binding(actor, row.binding_id, child=ARTIFACTS_SWITCH)
    visible = _hide_unswitched(narrow_artifacts(
        AdapterArtifact.objects.filter(pk=row.pk), actor, row.makerspace_id), row.makerspace_id).exists()
    if not visible or row.status != AdapterArtifact.Status.READY:
        raise NotFound()
    if row.kind in ("audio_recording", "log_bundle"):
        with makerspace_write_boundary((row.makerspace_id,), role="write", pii_tenants=()):
            audit.record(actor, "devices.adapter_artifact_viewed", makerspace=row.makerspace, target=row.binding.device,
                         meta={"device_id": str(row.binding.device_id), "artifact_id": str(row.pk), "kind": row.kind})
    return _signed(row)

def _owned_request(actor, request_id):
    from apps.machines.models import MachineServiceRequest
    request = MachineServiceRequest.objects.filter(pk=request_id).first()
    if request is None or (request.member_id or request.requester_id) != actor.pk:
        raise NotFound()
    require_adapters(request.makerspace_id, ARTIFACTS_SWITCH)
    return request

def _owner_rows(request):
    """READY owner-visible artifacts captured on this job's own assigned machine (L-A2)."""
    return AdapterArtifact.objects.filter(
        makerspace_id=request.makerspace_id, service_request_id=request.pk, kind__in=OWNER_KINDS,
        status=AdapterArtifact.Status.READY, binding__machine_id=request.assigned_machine_id)

def owner_list(actor, request_id):
    """The job owner sees the artifacts of THEIR job (never audio, never log bundles)."""
    return _owner_rows(_owned_request(actor, request_id))

def owner_url(actor, artifact_id):
    row = AdapterArtifact.objects.filter(pk=artifact_id, kind__in=OWNER_KINDS, status=AdapterArtifact.Status.READY,
                                         service_request_id__isnull=False).first()
    if row is None or not _owner_rows(_owned_request(actor, row.service_request_id)).filter(pk=row.pk).exists():
        raise NotFound()
    return _signed(row)

def _delete_bytes(row):
    """Both keys, every version, CONFIRMED; raises so the row is not marked purged over surviving bytes (L-A5)."""
    from apps.machines.service_storage import purge_upload
    purge_upload(row.object_key)

def due_artifacts(now):
    from django.db.models import Q
    return AdapterArtifact.objects.exclude(status=AdapterArtifact.Status.PURGED).filter(
        Q(expires_at__lte=now) | Q(status=AdapterArtifact.Status.PENDING,
                                   created_at__lte=now - timedelta(hours=PENDING_HOURS)))

def purge_expired(now=None, space_id=None):
    """Delete expired bytes and abandoned uploads, retaining the purged rows."""
    now = now or timezone.now()
    rows = due_artifacts(now)
    if space_id is not None:
        rows = rows.filter(makerspace_id=space_id)
    ready = eligible_retries(rows, "purge_attempted_at", now).order_by(*retry_order("purge_attempted_at", "expires_at"))
    done = 0
    for row in ready[:200].iterator(chunk_size=200):
        try:
            done += _purge_one(row, now)
        except Exception:
            logger.warning("adapter_artifact_purge_failed", extra={"artifact_id": str(row.pk)}, exc_info=True)
            record_delete_failure(rows, row, field="purge_attempted_at",
                                  action="devices.adapter_artifact_purge_failed", id_field="artifact_id", now=now)
    return done
