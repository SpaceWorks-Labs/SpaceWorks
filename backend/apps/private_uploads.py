"""Capability-configured private documents share staging and create-only promotion."""
from botocore.exceptions import ClientError
from botocore.parsers import ResponseParserError
from django.conf import settings

from apps.object_storage import delete_all_versions
from apps.storage_capabilities.contracts import CapabilityError
from apps.storage_capabilities.presigning import presign_upload
from apps.storage_capabilities.promotion import promote


def promotion_limit(max_bytes):
    if settings.SPACEWORKS_DEPLOYMENT_PROFILE == "free":
        return min(max_bytes, settings.FREE_MAX_PROMOTION_BYTES)
    return max_bytes


def presign(storage, key, content_type, max_bytes, *, exact_bytes=None):
    return presign_upload(storage._public_client(), backend_client=storage._client(),
        bucket=settings.AWS_STORAGE_BUCKET_NAME, key=storage.staging_key(key),
        content_type=content_type, max_bytes=promotion_limit(max_bytes),
        ttl=settings.EVIDENCE_URL_TTL_SECONDS, requested=settings.STORAGE_PRESIGN_METHOD, exact_bytes=exact_bytes)


def finalize(storage, key, max_bytes):
    from botocore.exceptions import BotoCoreError
    from apps.evidence.storage import StorageUnavailable
    try:
        return _finalize(storage, key, max_bytes)
    except (BotoCoreError, ClientError, OSError, ResponseParserError) as exc:
        raise StorageUnavailable from exc


def _finalize(storage, key, max_bytes):
    maximum = promotion_limit(max_bytes)
    client = storage._client()
    source = storage.staging_key(key)
    existing = storage.object_size(key)
    if existing is not None:
        delete_all_versions(client, bucket=settings.AWS_STORAGE_BUCKET_NAME, key=source)
        return existing
    try:
        head = client.head_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=source)
    except ClientError as exc:
        if str(exc.response.get("Error", {}).get("Code")) in {"404", "NoSuchKey", "NotFound"}:
            return None
        raise
    size = head["ContentLength"]
    if size > maximum and size <= max_bytes:
        raise CapabilityError("storage_free_promotion_limit_reached")
    if not 1 <= size <= maximum:
        return size  # The domain's existing validation renders the size refusal.
    try:
        result = promote(client, source_bucket=settings.AWS_STORAGE_BUCKET_NAME, source_key=source,
            destination_bucket=settings.AWS_STORAGE_BUCKET_NAME, destination_key=key,
            max_bytes=maximum, expected_etag=head.get("ETag"))
    except CapabilityError as exc:
        if exc.code != "storage_final_already_exists":
            raise
        size = storage.object_size(key)
        if size is None:
            return None
    else:
        size = result["size"]
    delete_all_versions(client, bucket=settings.AWS_STORAGE_BUCKET_NAME, key=source)
    return size


def legacy_promote(storage, source, target, maximum):
    from botocore.exceptions import BotoCoreError
    from apps.evidence.storage import StorageUnavailable
    try:
        return _legacy_promote(storage, source, target, maximum)
    except (BotoCoreError, ClientError, OSError, ResponseParserError) as exc:
        raise StorageUnavailable from exc


def _legacy_promote(storage, source, target, maximum):
    """Legacy SDK path: pin staging, bound memory, and never replace a final.

    CopyObject has no destination create-only condition. A raced copy could
    replace an attached file after its quota charge with different-sized bytes.
    """
    from apps.evidence.storage import StorageUnavailable
    client = storage._client()
    head = client.head_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=source)
    size = head["ContentLength"]
    if not 1 <= size <= maximum:
        return size
    params = {"Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": source}
    if head.get("VersionId") and head["VersionId"] != "null":
        params["VersionId"] = head["VersionId"]
    elif head.get("ETag"):
        params["IfMatch"] = head["ETag"]
    else:
        raise StorageUnavailable("Private upload snapshot could not be pinned.")
    response = client.get_object(**params)
    body = response["Body"]
    from tempfile import TemporaryFile
    try:
        with TemporaryFile(prefix="private-upload-") as snapshot:
            copied = 0
            while chunk := body.read(min(64 * 1024, maximum - copied + 1)):
                copied += len(chunk)
                if copied > maximum:
                    raise StorageUnavailable("Private upload size changed.")
                snapshot.write(chunk)
            if copied != size:
                raise StorageUnavailable("Private upload size changed.")
            body.close()
            snapshot.seek(0)
            try:
                client.put_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=target,
                    Body=snapshot, ContentLength=size, ContentType=response.get("ContentType", "application/octet-stream"),
                    IfNoneMatch="*")
            except ClientError as exc:
                if (exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 412
                        and exc.response.get("Error", {}).get("Code") != "PreconditionFailed"):
                    raise
    finally:
        body.close()
    return storage.object_size(target)
