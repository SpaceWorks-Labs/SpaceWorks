"""Promote one validated snapshot, without ever replacing a final public image."""

import logging

from botocore.exceptions import BotoCoreError, ClientError
from botocore.parsers import ResponseParserError
from django.conf import settings

from apps.evidence.image_validation import image_mime_from_bytes
from apps.evidence.storage import StorageUnavailable
from apps.storage_capabilities.presigning import public_image_staging_candidates

logger = logging.getLogger(__name__)


def is_missing_object(error):
    status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    code = error.response.get("Error", {}).get("Code")
    if status is None:
        return code in {"404", "NoSuchKey", "NotFound"}
    return status == 404 and code in {None, "", "404", "NoSuchKey", "NotFound"}


def _snapshot(client, key, result, *, bucket=None):
    try:
        response = client.get_object(Bucket=bucket or settings.PUBLIC_IMAGE_BUCKET, Key=key)
    except ClientError as exc:
        if is_missing_object(exc):
            return result("missing", None), None, None
        raise
    body = response["Body"]
    try:
        data = body.read(settings.PUBLIC_IMAGE_MAX_BYTES + 1)
    finally:
        body.close()
    size = len(data)
    if not size:
        return result("empty", size), None, None
    if size > settings.PUBLIC_IMAGE_MAX_BYTES:
        return result("too_large", size), None, None
    content_type = response.get("ContentType", "").split(";", 1)[0].strip().lower()
    mime = image_mime_from_bytes(data)
    extensions = settings.PUBLIC_IMAGE_ALLOWED_MIME.get(content_type, ())
    if mime != content_type or not extensions or not key.lower().endswith(tuple(extensions)):
        return result("invalid_image", size), None, None
    return result("ok", size), data, content_type


def _snapshot_after_upload(storage, client, key, attempts=10, delay_seconds=0.2):
    """Retry only absent objects; zero bytes and invalid uploads fail immediately."""
    for attempt in range(attempts):
        snapshot = _snapshot(client, key, storage.FinalizeResult)
        if snapshot[0].status != "missing" or attempt == attempts - 1:
            return snapshot
        storage.time.sleep(delay_seconds)


def _staged_snapshot(storage, client, candidates, attempts=10, delay_seconds=0.2):
    for attempt in range(attempts):
        for locator in candidates:
            snapshot = _snapshot(client, locator.key, storage.FinalizeResult, bucket=locator.bucket)
            if snapshot[0].status != "missing":
                return locator, snapshot
        if attempt < attempts - 1:
            storage.time.sleep(delay_seconds)
    return None, snapshot


def _discard_staging(storage, client, locator):
    if locator.bucket == settings.PUBLIC_IMAGE_BUCKET:
        storage.delete_object(locator.key)
        return
    from apps.object_storage import delete_all_versions

    try:
        delete_all_versions(client, bucket=locator.bucket, key=locator.key)
    except (BotoCoreError, ClientError, OSError, ResponseParserError):
        logger.warning("public_image_staging_delete_failed", extra={"error_code": "storage_unavailable"})


def finalize(storage, object_key):
    """POST and PUT share the same bounded validation and conditional promotion.

    Read the body once: a client replacing staging during validation cannot change
    the bytes we promote. If another finalizer wins, validate and size its final
    object instead. No database lock is held across these object-store calls.
    """
    candidates = public_image_staging_candidates(
        object_key, private_bucket=settings.AWS_STORAGE_BUCKET_NAME, public_bucket=settings.PUBLIC_IMAGE_BUCKET,
    )
    try:
        client = storage._client()
        existing, _, _ = _snapshot(client, object_key, storage.FinalizeResult)
        if existing.status != "missing":
            if existing.status == "ok":
                for locator in candidates:
                    _discard_staging(storage, client, locator)
            return existing
        locator, (checked, data, content_type) = _staged_snapshot(storage, client, candidates)
        if checked.status != "ok":
            if locator is not None:
                _discard_staging(storage, client, locator)
            return checked
        try:
            client.put_object(Bucket=settings.PUBLIC_IMAGE_BUCKET, Key=object_key,
                              Body=data, ContentType=content_type, IfNoneMatch="*")
        except ClientError as exc:
            if (exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 412
                    and exc.response.get("Error", {}).get("Code") != "PreconditionFailed"):
                raise
        # Size the winning immutable object, including after a raced promotion.
        final, _, _ = _snapshot_after_upload(storage, client, object_key)
        if final.status == "ok":
            _discard_staging(storage, client, locator)
        return final
    except (BotoCoreError, ClientError, OSError, ResponseParserError) as exc:
        raise StorageUnavailable from exc
