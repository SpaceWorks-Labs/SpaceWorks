"""Private attachment storage for machine service requests."""
from django.utils.translation import gettext
from dataclasses import dataclass
import logging
import re
import uuid

from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.evidence.storage import StorageUnavailable
from apps.maker_file_formats import (
    STRICT_MIME_BY_EXTENSION,
    allowed_pair,
    extension_from_name,
    has_required_signature,
    sniff_pdf_or_image,
)
from apps.machines import storage as machine_storage
from apps.machines.models import ServiceRequestFile
from apps.machines.service_file_policies import get_policy, policy_for_queue, policy_for_request
from apps.makerspaces import limits  # noqa: F401  (patched here by tests; used by the attach module)
from apps.object_storage import delete_all_versions

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ServiceObjectValidationResult:
    size: int
    content_type: str


def _client():
    return machine_storage._client()


def _public_client():
    return machine_storage._public_client()


def service_object_key(makerspace_id, context_id):
    return f"machine/{makerspace_id}/{context_id}/service/{uuid.uuid4().hex}"


def staging_key(object_key):
    return machine_storage.staging_key(object_key)


def validate_upload_declaration(policy, filename, content_type):
    ext = extension_from_name(filename)
    if not allowed_pair(ext, content_type, policy.allowed_extensions, policy.allowed_mimes):
        raise ValidationError({"filename": gettext("Unsupported attachment extension or content type.")}, code="invalid_attachment")


def policy_for_file(file):
    """Use the immutable policy snapshot retained with the staged file."""
    return get_policy(file.file_policy_name, file.file_policy_version)


def create_staged_file(service_request, *, actor, filename, content_type, size=None):
    policy = policy_for_request(service_request)
    if service_request.queue_id:
        queue = service_request.queue
        machine, context_id = None, f"queue-{queue.pk}"
        makerspace = queue.makerspace
    else:
        machine = service_request.bucket.machine
        queue, context_id, makerspace = None, machine.pk, machine.makerspace
    validate_upload_declaration(policy, filename, content_type)
    limits.check_upload_headroom(makerspace)  # #234: storage full refuses before the upload
    upload = ServiceRequestFile.objects.create(
        makerspace=makerspace, machine=machine, queue=queue,
        kind=ServiceRequestFile.Kind.ATTACHMENT,
        object_key=service_object_key(makerspace.pk, context_id),
        content_type=content_type.lower().strip(),
        original_filename=filename,
        owner_user_id=actor.pk,
        file_policy_name=policy.name,
        file_policy_version=policy.version,
    )
    try:
        presigned = presigned_upload(upload.object_key, upload.content_type, policy.max_bytes, **({"exact_bytes": size} if size is not None else {}))
    except Exception:
        upload.delete()
        raise
    audit.record(
        actor, "machine_service.file_staged", makerspace=makerspace,
        target=upload, meta={"request_id": service_request.pk, "file_id": upload.pk},
    )
    return upload, presigned


def create_staged_queue_file(queue, *, actor, filename, content_type, kind=ServiceRequestFile.Kind.MODEL, size=None):
    """Stage a public queued-service file before its request exists.

    Public printing uses this during the B4 compatibility period: the queue is
    already authoritative, while the request is only created after upload.
    """
    policy = policy_for_queue(queue)
    validate_upload_declaration(policy, filename, content_type)
    limits.check_upload_headroom(queue.makerspace)  # #234
    upload = ServiceRequestFile.objects.create(
        makerspace=queue.makerspace, queue=queue,
        kind=kind,
        object_key=service_object_key(queue.makerspace_id, f"queue-{queue.pk}"),
        content_type=content_type.lower().strip(), original_filename=filename,
        owner_user_id=actor.pk, file_policy_name=policy.name,
        file_policy_version=policy.version,
    )
    try:
        presigned = presigned_upload(upload.object_key, upload.content_type, policy.max_bytes, **({"exact_bytes": size} if size is not None else {}))
    except Exception:
        upload.delete()
        raise
    audit.record(
        actor, "machine_service.file_staged", makerspace=queue.makerspace,
        target=upload, meta={"queue_id": queue.pk, "file_id": upload.pk},
    )
    return upload, presigned

from apps.makerspaces.storage_reservations import reserved_presign


@reserved_presign(lambda max_bytes: max_bytes, public=False)
def presigned_upload(object_key, content_type, max_bytes, *, exact_bytes=None):
    from apps.private_uploads import presign as shared_presign
    import sys
    try:
        return shared_presign(sys.modules[__name__], object_key, content_type, max_bytes, exact_bytes=exact_bytes)
    except (BotoCoreError, ClientError) as exc:
        raise StorageUnavailable from exc


def _head(object_key):
    try:
        return _client().head_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=object_key)
    except ClientError as exc:
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        code = exc.response.get("Error", {}).get("Code")
        if status == 404 or code in {"404", "NoSuchKey", "NotFound"}:
            return None
        raise StorageUnavailable from exc
    except BotoCoreError as exc:
        raise StorageUnavailable from exc


def object_size(object_key):
    response = _head(object_key)
    return None if response is None else int(response["ContentLength"])


def delete_object(object_key):
    try:
        delete_all_versions(
            _client(), bucket=settings.AWS_STORAGE_BUCKET_NAME, key=object_key
        )
    except (BotoCoreError, ClientError):
        logger.exception("Failed to delete machine service object %s.", object_key)


def purge_object(object_key):
    """Delete every version of one key and CONFIRM it, or raise ``StorageUnavailable``.

    For retention and purge paths, which may mark a row purged only after the bytes are really gone (L-A5);
    ``delete_object`` stays best-effort for compensation paths that must not mask the original error.
    """
    try:
        delete_all_versions(_client(), bucket=settings.AWS_STORAGE_BUCKET_NAME, key=object_key)
    except Exception as exc:  # noqa: BLE001 - every storage failure is the same retryable outcome
        raise StorageUnavailable from exc


def purge_upload(object_key):
    """Both keys of an upload (final and staging), confirmed; raises so the caller leaves the row for a retry."""
    purge_object(object_key)
    purge_object(staging_key(object_key))


def cleanup_upload(object_key):
    delete_object(object_key)
    delete_object(staging_key(object_key))


def _pinned_source(source, head):
    """CopySource pinned to the exact staged object that was measured: its version, else its ETag."""
    copy_source = {"Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": source}
    extra = {}
    if head.get("VersionId") and head["VersionId"] != "null":
        copy_source["VersionId"] = head["VersionId"]
    elif head.get("ETag"):
        extra["CopySourceIfMatch"] = head["ETag"]
    return copy_source, extra


def finalize_upload(object_key, max_bytes):
    """Promote the staged upload to the final key exactly once, pinned to the object that was measured.

    Every presign targets staging (both modes), so the final key is written only here. A final object that already
    exists was promoted earlier (or written by a pre-fix POST presign) and wins: staging is discarded, so a
    still-valid presign can never replace an accepted object. Callers validate the FINAL key afterwards.
    """
    final_size = object_size(object_key)
    if final_size is not None:
        delete_object(staging_key(object_key))
        return final_size
    source = staging_key(object_key)
    head = _head(source)
    if head is None:
        return None
    size = int(head["ContentLength"])
    if not 1 <= size <= max_bytes:
        return size
    import sys
    from apps.private_uploads import legacy_promote
    legacy_promote(sys.modules[__name__], source, object_key, max_bytes)
    delete_object(source)
    final_size = object_size(object_key)
    if final_size is None or not 1 <= final_size <= max_bytes:
        delete_object(object_key)
    return final_size


def validate_service_object(file, policy):
    size = object_size(file.object_key)
    if size is None:
        raise ValidationError({"file_id": gettext("Uploaded attachment was not found.")}, code="invalid_attachment")
    if not 1 <= size <= policy.max_bytes:
        raise ValidationError({"file_id": gettext("Uploaded attachment exceeds the size limit.")}, code="invalid_attachment")
    try:
        response = _client().get_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=file.object_key)
        data = response["Body"].read(policy.max_bytes)
        stored_content_type = str(response.get("ContentType", "")).lower().strip()
    except (BotoCoreError, ClientError, OSError) as exc:
        raise StorageUnavailable from exc
    ext = extension_from_name(file.original_filename)
    if not allowed_pair(ext, stored_content_type, policy.allowed_extensions, policy.allowed_mimes):
        raise ValidationError({"file_id": gettext("Attachment extension and content type do not match.")}, code="invalid_attachment")
    sniffed = sniff_pdf_or_image(data)
    strict_mime = STRICT_MIME_BY_EXTENSION.get(ext)
    if strict_mime or sniffed:
        if not strict_mime or stored_content_type != strict_mime or sniffed != strict_mime:
            raise ValidationError({"file_id": gettext("Attachment content does not match its extension.")}, code="invalid_attachment")
        content_type = sniffed
    elif not has_required_signature(ext, data):
        raise ValidationError({"file_id": gettext("Attachment signature is invalid.")}, code="invalid_attachment")
    else:
        content_type = stored_content_type
    return ServiceObjectValidationResult(size=size, content_type=content_type)


def presigned_get_url(object_key, filename):
    try:
        return _public_client().generate_presigned_url(
            "get_object", Params={
                "Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": object_key,
                "ResponseContentDisposition": f'attachment; filename="{filename}"',
                "ResponseContentType": "application/octet-stream",
            },
            ExpiresIn=settings.EVIDENCE_URL_TTL_SECONDS,
        )
    except (BotoCoreError, ClientError) as exc:
        raise StorageUnavailable from exc


def presigned_job_file_url(file):
    """Sign the unchanged object under a safe name using its upload policy's extension."""
    from apps.maker_formats.errors import FormatError
    from apps.maker_formats.registry import extension_from_name as maker_extension
    try:
        extension = (maker_extension(file.original_filename) if file.file_policy_name == "maker_formats"
                     else extension_from_name(file.original_filename))
        allowed = policy_for_file(file).allowed_extensions
    except (FormatError, DjangoValidationError):
        extension, allowed = "", ()
    if extension not in allowed or not re.fullmatch(r"[a-z0-9]+(?:\.[a-z0-9]+)*", extension):
        extension = "bin"
    filename = f"job-{file.service_request_id}-file-{file.pk}.{extension}"
    return presigned_get_url(file.object_key, filename)


def presigned_download_url(object_key, content_type, *, filename):
    """A signed GET that always downloads with a fixed, server-chosen type: stored bytes never render as a page on
    the storage origin, whatever was uploaded. ``<img>``/``<video>`` tags still display it."""
    try:
        return _public_client().generate_presigned_url(
            "get_object", Params={
                "Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": object_key,
                "ResponseContentDisposition": f'attachment; filename="{filename}"', "ResponseContentType": content_type,
            }, ExpiresIn=settings.EVIDENCE_URL_TTL_SECONDS,
        )
    except (BotoCoreError, ClientError) as exc:
        raise StorageUnavailable from exc


# Attach/delete live in a sibling module; re-exported so existing imports keep resolving.
from apps.machines.service_storage_attach import delete_staged_file, finalize_file  # noqa: E402,F401
