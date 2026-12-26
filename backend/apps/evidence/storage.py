from dataclasses import dataclass
from contextlib import nullcontext
from collections.abc import Mapping
import logging
import uuid

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError
from botocore.parsers import ResponseParserError
from django.conf import settings
from django.db import transaction

from apps.storage_clients import TRANSPORT
from apps.evidence.image_validation import allowed_mime_for_key, detect_mime_for_key
from apps.object_storage import delete_all_versions, deletion_contract
from apps.storage_capabilities import CapabilityError, capabilities_for
from apps.storage_capabilities.budget import checkpoint, client_options
from apps.storage_capabilities.deletion import version_pages
from apps.storage_capabilities.presigning import presign_upload
from apps.storage_capabilities.runtime import configured_contracts
from apps.storage_capabilities.promotion import promote


logger = logging.getLogger(__name__)


class StorageUnavailable(Exception):
    pass


class EvidenceObjectValidationError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class EvidenceValidationResult:
    size: int
    content_type: str

def _s3_client(endpoint_url):
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID or None,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY or None,
        aws_session_token=getattr(settings, "AWS_SESSION_TOKEN", None) or None,
        region_name=settings.AWS_S3_REGION_NAME,
        config=Config(
            signature_version=settings.AWS_S3_SIGNATURE_VERSION,
            s3={"addressing_style": settings.AWS_S3_ADDRESSING_STYLE},
            **{**TRANSPORT, **client_options()},
        ),
    )


def _client():
    client = _s3_client(settings.AWS_S3_ENDPOINT_URL)
    capabilities_for(client, settings.AWS_STORAGE_BUCKET_NAME, required=True, role="private")
    return client


def _public_client():
    return _s3_client(settings.AWS_S3_PUBLIC_ENDPOINT_URL)


def evidence_object_key(makerspace_id, evidence_type):
    return f"evidence/{makerspace_id}/{evidence_type}/{uuid.uuid4().hex}"


def staging_key(final_key):
    return f"staging/{final_key}"


def delete_object(object_key):
    try:
        delete_all_versions(_client(), bucket=settings.AWS_STORAGE_BUCKET_NAME, key=object_key)
        return True
    except (BotoCoreError, ClientError, OSError, ResponseParserError):
        logger.warning("evidence_object_delete_failed")
        return False


def delete_object_strict(object_key, *, operation_key=None):
    """Delete every version and report whether a current object was visible."""
    existed = object_exists(object_key)
    try:
        delete_all_versions(
            _client(),
            bucket=settings.AWS_STORAGE_BUCKET_NAME,
            key=object_key,
            require_version_listing=True,
            **({"operation_key": operation_key} if operation_key is not None else {}),
        )
    except (BotoCoreError, ClientError, CapabilityError, ResponseParserError) as exc:
        raise StorageUnavailable from exc
    return "deleted" if existed else "absent_or_version_only"


def newest_version(object_key, *, accept=lambda row: True):
    """The listing row of the newest stored version (that `accept` takes) of a hidden key, or None."""
    try:
        client, bucket = _client(), settings.AWS_STORAGE_BUCKET_NAME
        if deletion_contract(client, bucket):
            return None  # a never-versioned bucket keeps no history
        found = [row for page in version_pages(client, bucket=bucket, prefix=object_key)
                 for row in page.get("Versions", ()) if row.get("Key") == object_key and accept(row)]
        return max(found, key=lambda row: row["LastModified"]) if found else None
    except (BotoCoreError, ClientError, OSError, ResponseParserError, KeyError, TypeError) as exc:
        raise StorageUnavailable from exc


def copy_object(source_key, dest_key, *, version_id=None, exact_bytes=None):
    """`exact_bytes`: the size recorded at acceptance; it counts, not today's limit (decision 2309)."""
    limit = exact_bytes or settings.EVIDENCE_MAX_BYTES

    def validate(snapshot, size):
        if exact_bytes and size != exact_bytes:
            raise EvidenceObjectValidationError("size_changed", "Evidence object size changed.")
        mime = detect_mime_for_key(dest_key, snapshot.read(limit + 1))
        if mime not in allowed_mime_for_key(dest_key, settings.EVIDENCE_ALLOWED_MIME):
            raise EvidenceObjectValidationError("invalid_image", "Evidence object is not a valid image.")
        return mime

    try:
        promote(
            _client(), source_bucket=settings.AWS_STORAGE_BUCKET_NAME,
            source_key=source_key, destination_bucket=settings.AWS_STORAGE_BUCKET_NAME,
            destination_key=dest_key, max_bytes=limit,
            validate=validate, source_version=version_id,
        )
    except (BotoCoreError, ClientError, OSError, ResponseParserError, KeyError, TypeError) as exc:
        raise StorageUnavailable from exc


def finalize_upload(evidence, max_bytes):
    from apps.evidence.finalization_completed import completed_result

    if transaction.get_connection().in_atomic_block:
        completed = completed_result(evidence)
        if completed is not None:
            # Replay may recreate staging through a still-valid presign. Delete it
            # after the domain transaction releases its locks; never promote again.
            transaction.on_commit(lambda: delete_object(staging_key(evidence.object_key)))
            return completed
    from apps.evidence.finalization import FinalizationInProgress
    from apps.evidence.finalization import finalize_upload as finalize_evidence_upload

    try:
        return finalize_evidence_upload(evidence, max_bytes)
    except FinalizationInProgress as exc:
        raise StorageUnavailable from exc


def presigned_upload(object_key, content_type, max_bytes=None, *, exact_bytes=None):
    """Presign staging, reserving card-photo capacity at its domain ceiling."""
    maximum = min(max_bytes or settings.EVIDENCE_MAX_BYTES, settings.EVIDENCE_MAX_BYTES)
    if exact_bytes is not None:
        if type(exact_bytes) is not int or not 1 <= exact_bytes <= maximum:
            from django.utils.translation import gettext
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"code": "upload_limit", "detail": gettext("Upload exceeds the size limit.")})
        maximum = exact_bytes
    # Evidence's owning service already holds its reservation transaction. Keep
    # this low-level signing path database-free for pre-existing evidence keys.
    with transaction.atomic() if not object_key.startswith("evidence/") else nullcontext():
        if not object_key.startswith("evidence/"):
            from apps.makerspaces.storage_reservations import presign_reservation, cover_authorization
            presign_reservation(object_key, maximum,
                bucket=settings.AWS_STORAGE_BUCKET_NAME, staged=staging_key(object_key), ttl=settings.EVIDENCE_URL_TTL_SECONDS)
        try:
            upload = presign_upload(
                _public_client(), backend_client=_client(),
                bucket=settings.AWS_STORAGE_BUCKET_NAME, key=staging_key(object_key),
                content_type=content_type, max_bytes=maximum,
                ttl=settings.EVIDENCE_URL_TTL_SECONDS, requested=settings.STORAGE_PRESIGN_METHOD, exact_bytes=exact_bytes,
            )
            if not object_key.startswith("evidence/"):
                cover_authorization(object_key, settings.EVIDENCE_URL_TTL_SECONDS)
            return upload
        except (BotoCoreError, ClientError, OSError, ResponseParserError) as exc:
            raise StorageUnavailable from exc


def uses_put_uploads():
    """Resolve accounting policy without creating an SDK client under a row lock."""
    requested = settings.STORAGE_PRESIGN_METHOD
    if requested in {"put", "post"}:
        return requested == "put"
    contract = configured_contracts().get("private")
    if contract is None:
        raise CapabilityError("storage_auto_requires_capability_contract")
    return contract.presign_method(requested) == "put"


def validate_evidence_object(object_key):
    try:
        s3 = _client()
    except (BotoCoreError, ClientError, OSError, ResponseParserError) as exc:
        raise StorageUnavailable from exc
    head = _object_head(object_key, client=s3)
    if head is None:
        raise EvidenceObjectValidationError("missing", "Evidence object was not found.")
    size = head["ContentLength"]
    if size == 0:
        raise EvidenceObjectValidationError("empty", "Evidence object is empty.")
    if size > settings.EVIDENCE_MAX_BYTES:
        raise EvidenceObjectValidationError("too_large", "Evidence object exceeds the size limit.")

    body = None
    try:
        params = {"Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": object_key}
        if head.get("VersionId") and head["VersionId"] != "null":
            params["VersionId"] = head["VersionId"]
        elif head.get("ETag"):
            params["IfMatch"] = head["ETag"]
        else:
            raise StorageUnavailable("Evidence snapshot could not be pinned.")
        checkpoint()
        response = s3.get_object(**params)
        if not isinstance(response, Mapping):
            raise StorageUnavailable
        body = response.get("Body")
        if not callable(getattr(body, "read", None)) or not callable(getattr(body, "close", None)):
            raise StorageUnavailable
        data = body.read(settings.EVIDENCE_MAX_BYTES + 1)
        if not isinstance(data, bytes):
            raise StorageUnavailable
    except (BotoCoreError, ClientError, ResponseParserError, OSError, KeyError, TypeError, ValueError) as exc:
        raise StorageUnavailable from exc
    finally:
        if callable(getattr(body, "close", None)):
            try:
                body.close()
            except (BotoCoreError, OSError, TypeError, ValueError) as exc:
                raise StorageUnavailable from exc
    if len(data) != size:
        raise EvidenceObjectValidationError("size_changed", "Evidence object size changed.")

    content_type = detect_mime_for_key(object_key, data)
    if content_type not in allowed_mime_for_key(object_key, settings.EVIDENCE_ALLOWED_MIME):
        raise EvidenceObjectValidationError("invalid_image", "Evidence object is not a valid image.")
    return EvidenceValidationResult(size=size, content_type=content_type)

def presigned_get_url(object_key, *, filename=None, content_type=None):
    params = {"Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": object_key}
    if filename is not None:
        from django.utils.http import content_disposition_header

        receipt_extensions = {
            "application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
        }
        extension = receipt_extensions.get(content_type)
        params["ResponseContentDisposition"] = content_disposition_header(True, f"{filename}.{extension or 'bin'}")
        params["ResponseContentType"] = content_type if extension else "application/octet-stream"
    try:
        _client()  # verify the private role using the backend API identity
        return _public_client().generate_presigned_url(
            "get_object",
            Params=params,
            ExpiresIn=settings.EVIDENCE_URL_TTL_SECONDS,
        )
    except (BotoCoreError, ClientError, OSError, ResponseParserError) as exc:
        raise StorageUnavailable from exc


def object_exists(object_key):
    return _object_head(object_key) is not None


def object_size(object_key):
    head = _object_head(object_key)
    return head["ContentLength"] if head is not None else None


def object_head(object_key):
    return _object_head(object_key)


def _object_head(object_key, *, client=None):
    try:
        checkpoint()
        response = (client if client is not None else _client()).head_object(
            Bucket=settings.AWS_STORAGE_BUCKET_NAME,
            Key=object_key,
        )
    except ClientError as exc:
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        code = exc.response.get("Error", {}).get("Code")
        if code in {"404", "NoSuchKey", "NotFound"} or (not code and status == 404):
            return None
        raise StorageUnavailable from exc
    except (BotoCoreError, OSError, ResponseParserError) as exc:
        raise StorageUnavailable from exc
    size = response.get("ContentLength") if isinstance(response, Mapping) else None
    if type(size) is not int or size < 0:
        raise StorageUnavailable("Evidence object size is invalid.")
    return response
