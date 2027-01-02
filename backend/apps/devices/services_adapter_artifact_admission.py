"""Validation and durable request-side receipts for signed artifact uploads."""
import uuid
from datetime import timedelta
from urllib.parse import urlsplit

from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.db.models import Sum
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.devices.adapters.caps.artifact_upload import LIMITS, REQUEST
from apps.devices.adapters.schema import errors
from apps.devices.models import AdapterArtifact, AdapterCommand, AdapterWatch
from apps.devices.report_replay import intent_sha256, receipt_key_matches, target_audits
from apps.devices.services_adapter_core import AdapterError
from apps.devices.services_adapter_recording import check_media_quota
from apps.managed_hosting.extra_quotas import check_extra_quota, check_storage_class
from apps.makerspaces import limits
from apps.makerspaces.limits_uploads import STORAGE_CLASS_KEYS
from apps.makerspaces.limits_usage import _storage
from apps.private_uploads import promotion_limit
from apps.storage_capabilities import runtime, verification
from apps.storage_capabilities.contracts import CapabilityError
from apps.storage_capabilities.presigning import _upload_method

CONTENT_TYPES = {
    "timelapse": {"video/mp4", "video/webm"},
    "thumbnail": {"image/jpeg", "image/png", "image/webp"},
    "preview": {"image/jpeg", "image/png", "image/webp"},
    "failure_snapshot": {"image/jpeg", "image/png", "image/webp"},
    "log_bundle": {"application/gzip", "application/zip", "text/plain"},
    "audio_recording": {"audio/ogg", "audio/webm", "audio/mpeg", "audio/wav"},
}


def _validate_links(device, binding, body, artifact_id=None):
    if body["kind"] == "log_bundle":
        command = AdapterCommand.objects.filter(
            pk=body.get("command_id"), binding=binding, device=device, makerspace_id=device.makerspace_id,
            device_key_version=device.key_version, capability="diagnostics", command="log_bundle",
            status__in=(AdapterCommand.Status.LEASED, AdapterCommand.Status.SUCCEEDED)).first()
        if command is None or AdapterArtifact.objects.filter(command_id=command.pk).exclude(pk=artifact_id).exists():
            raise AdapterError("log_bundle_not_requested", "No open log bundle request matches.", status_code=409)
    if body["kind"] == "audio_recording":
        watch = AdapterWatch.objects.filter(binding=binding, status=AdapterWatch.Status.ACTIVE, audio=True, record=True,
                                            audio_notice_ack=True, expires_at__gt=timezone.now()).exists()
        if not watch:
            raise AdapterError("audio_recording_not_consented", "Audio is recorded only during a watch whose notice "
                               "was acknowledged.", status_code=409)
    request_id = body.get("service_request_id")
    if request_id is not None:
        from apps.machines.models import MachineServiceRequest
        # The job must run on THIS binding's machine; a door/space binding links no job. One 404 for all misses.
        if binding.machine_id is None or not MachineServiceRequest.objects.filter(
                pk=request_id, makerspace_id=device.makerspace_id, assigned_machine_id=binding.machine_id).exists():
            raise AdapterError("invalid_link", "That job is not assigned to this binding's machine.", status_code=404)


def _upload_intent(body):
    values = {key: value for key, value in body.items() if key not in ("operation_id", "binding_id")}
    if isinstance(values.get("command_id"), str):
        try:
            values["command_id"] = str(uuid.UUID(values["command_id"]))
        except ValueError:
            pass
    return intent_sha256(values)


def upload_receipt(device, binding, row):
    if row.created_at < binding.created_at:
        return None
    proof = target_audits(device).filter(
        actor__isnull=True, action="devices.adapter_artifact_requested",
        meta__artifact_id=str(row.pk), meta__binding_id=str(binding.pk),
    ).values_list("meta", flat=True).first()
    if not receipt_key_matches(device, (proof or {}).get("key_version"), recorded_at=row.created_at):
        return None
    return proof or {}


def upload_intent_matches(row, receipt, body):
    if "intent_sha256" in receipt:
        return receipt["intent_sha256"] == _upload_intent(body)
    if errors(REQUEST, body):
        return False
    # HEAD recorded the server's capture time, independent of the submitted captured_at.
    fields = ("kind", "size_bytes", "content_type", "service_request_id", "session_id", "command_id")
    original = {field: getattr(row, field) for field in fields}
    submitted = {field: body.get(field) for field in fields}
    return _upload_intent(original) == _upload_intent(submitted)


def validate_upload_format(body):
    kind = body["kind"]
    cap, _days = LIMITS[kind]
    size = body["size_bytes"]
    if size > cap:
        raise AdapterError("artifact_too_large", "The artifact is larger than this kind allows.", status_code=413,
                           max_bytes=cap)
    if body["content_type"] not in CONTENT_TYPES[kind]:
        raise AdapterError("content_type_not_allowed", "That content type is not allowed for this kind.")
    return cap


def admit_fresh_upload(makerspace, device, binding, body):
    """Read-only admission for a fresh declaration, including one with a concealed reservation."""
    cap = validate_upload_format(body)
    size = body["size_bytes"]
    _validate_links(device, binding, body)
    check_extra_quota(makerspace, "adapter_artifacts")
    check_media_quota(makerspace, size)
    _check_tenant_storage(makerspace, size)
    try:
        _check_provider(size, cap)
    except (BotoCoreError, ClientError) as exc:
        raise AdapterError("storage_unavailable", "Storage is unavailable; retry.", status_code=503) from exc


def _check_tenant_storage(makerspace, size):
    """Apply the presign reservation's tenant limits without acquiring storage debt."""
    limits.check_upload_size(makerspace, size)
    budget = limits.resource_limit(makerspace, "storage")
    if budget is not None and _storage(makerspace) + size > budget:
        message = gettext("You've reached the free storage limit for this space — ask the operator to raise it or self-host.")
        raise ValidationError({"limit": message, "code": "limit_reached", "detail": message})
    check_storage_class(makerspace, STORAGE_CLASS_KEYS["public_image"], size)


def _check_provider(size, cap):
    from apps.machines import service_storage

    ttl = settings.EVIDENCE_URL_TTL_SECONDS
    requested = settings.STORAGE_PRESIGN_METHOD
    if type(ttl) is not int or not 1 <= ttl <= 604800:
        raise CapabilityError("storage_presign_ttl_invalid")
    if not 1 <= size <= promotion_limit(cap):
        raise CapabilityError("storage_upload_limit_invalid")
    signing = service_storage._public_client()
    host = urlsplit(signing.meta.endpoint_url).hostname or ""
    if host == "r2.dev" or host.endswith(".r2.dev"):
        raise CapabilityError("storage_presign_requires_api_endpoint")
    client = service_storage._client()
    bucket = settings.AWS_STORAGE_BUCKET_NAME
    contract, state = runtime.capabilities_and_state(client, bucket, required=True, role="private")
    method = _upload_method(contract, state, requested)
    if contract is not None:
        contract.validate_upload_limit(size)
    # Imported here: a full-profile start must load no free-profile module.
    from apps.operations.cloud_quotas import storage as capacity

    if not capacity.enabled():
        return
    if contract is None:
        raise CapabilityError("storage_account_binding_required")
    if requested == "auto" and contract.versioning != "never_versioned":
        method = _upload_method(contract, state, "put")
    if method == "post" and contract.versioning != "never_versioned":
        raise CapabilityError("storage_free_replayable_post_refused")
    if method == "put":
        runtime.require_capability(client, bucket, "conditional_create", role="private")
        if verification.verified_state(contract).facts.get("put_conditional_presign") is not True:
            raise CapabilityError("storage_put_conditional_presign_unproven")
    _check_deployment_capacity(contract.identity.fingerprint, size)


def _check_deployment_capacity(identity, size):
    """Preflight the same byte debt the signer will reserve under the deployment lock."""
    from apps.operations.models import CloudObjectAccount, CloudObjectReservation

    identities = {contract.identity.fingerprint for contract in runtime.configured_contracts().values()}
    if identity not in identities:
        raise CapabilityError("storage_account_binding_required")
    accounts = list(CloudObjectAccount.objects.filter(pk__in=identities))
    cutoff = timezone.now() - timedelta(seconds=1800)
    if len(accounts) != len(identities) or any(
            account.used is None or account.sampled_at is None or account.sampled_at < cutoff or account.reason
            for account in accounts):
        raise CapabilityError("storage_usage_refresh_required")
    pending = CloudObjectReservation.objects.filter(state__in=("reserved", "writing", "uncertain")).aggregate(
        total=Sum("bytes"))["total"] or 0
    cap = settings.FREE_OBJECT_CAP_BYTES
    if cap is None or sum(account.used for account in accounts) + pending + size > cap:
        raise CapabilityError("storage_account_cap_reached")


