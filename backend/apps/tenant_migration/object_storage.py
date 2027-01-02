"""Bounded storage operations for tenant-import staging and promotion."""

import hashlib
from pathlib import Path
import uuid

from botocore.exceptions import BotoCoreError, ClientError
from botocore.parsers import ResponseParserError
from django.apps import apps
from django.conf import settings

from apps.backup.storage import client
from apps.object_storage import delete_all_versions
from apps.backup.capture_managers import every_row
from apps.storage_capabilities.constants import OBJECT_STREAM_CHUNK_BYTES


class TenantObjectStorageError(RuntimeError):
    pass


def bucket_name(bucket_kind):
    if bucket_kind == "private":
        return settings.AWS_STORAGE_BUCKET_NAME
    if bucket_kind == "public_image":
        return settings.PUBLIC_IMAGE_BUCKET
    raise TenantObjectStorageError(f"Unsupported bucket kind: {bucket_kind!r}.")


def upload_staged(staging_key, path):
    try:
        with Path(path).open("rb") as handle:
            client().upload_fileobj(
                handle,
                settings.AWS_STORAGE_BUCKET_NAME,
                staging_key,
                ExtraArgs={"ContentType": "application/octet-stream"},
            )
    except (ResponseParserError, BotoCoreError, ClientError, OSError) as exc:
        raise TenantObjectStorageError(
            f"Could not stage tenant import object {staging_key!r}."
        ) from exc


def copy_from_staging(staging_key, bucket_kind, target_key, content_type=""):
    try:
        params = {
            "Bucket": bucket_name(bucket_kind),
            "CopySource": {
                "Bucket": settings.AWS_STORAGE_BUCKET_NAME,
                "Key": staging_key,
            },
            "Key": target_key,
        }
        if content_type:
            params.update(
                ContentType=content_type,
                MetadataDirective="REPLACE",
            )
        # With no source ContentType, COPY retains the staging upload's
        # application/octet-stream value: this backend's normal safe default.
        client().copy_object(
            **params,
        )
    except (ResponseParserError, BotoCoreError, ClientError) as exc:
        raise TenantObjectStorageError(
            f"Could not promote tenant import object {target_key!r}."
        ) from exc


def digest_object(bucket_kind, object_key):
    try:
        response = client().get_object(
            Bucket=bucket_name(bucket_kind),
            Key=object_key,
        )
        digest = hashlib.sha256()
        size = 0
        body = response.get("Body") if isinstance(response, dict) else None
        if not callable(getattr(body, "read", None)) or not callable(getattr(body, "close", None)):
            raise TenantObjectStorageError(f"Could not verify tenant import object {object_key!r}.")
        try:
            while chunk := body.read(OBJECT_STREAM_CHUNK_BYTES):
                size += len(chunk)
                digest.update(chunk)
        finally:
            body.close()
        return size, digest.hexdigest()
    except (ResponseParserError, BotoCoreError, ClientError, OSError) as exc:
        raise TenantObjectStorageError(
            f"Could not verify tenant import object {object_key!r}."
        ) from exc


def object_exists(bucket_kind, object_key):
    try:
        client().head_object(Bucket=bucket_name(bucket_kind), Key=object_key)
        return True
    except ClientError as exc:
        error = exc.response.get("Error", {}).get("Code")
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if error in {"404", "NoSuchKey", "NotFound"} or status == 404:
            return False
        raise TenantObjectStorageError(
            f"Could not inspect target object {object_key!r}."
        ) from exc
    except (BotoCoreError, ResponseParserError) as exc:
        raise TenantObjectStorageError(
            f"Could not inspect target object {object_key!r}."
        ) from exc


def _receipt_reserved(bucket_kind, key):
    """A cleanup receipt can delete its reserved locator even while bytes are absent."""
    from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt

    if TenantPurgeObjectReceipt.objects.filter(bucket=bucket_name(bucket_kind), object_key=key).exists():
        return True
    if bucket_kind != "private":
        return False
    from apps.evidence.models import EvidenceAbandonedUploadReceipt

    from django.db.models import Q
    evidence_keys = [key]
    if key.startswith("staging/"):
        evidence_keys.append(key[len("staging/"):])
    if EvidenceAbandonedUploadReceipt.objects.filter(object_key__in=evidence_keys).exists():
        return True
    for label, fields in (("events.EventAssetObligation", ("object_key", "staging_key", "verification_key")),
                          ("events.BadgePrintCleanupReceipt", ("object_key",))):
        try:
            model = apps.get_model(label)
        except LookupError:
            continue
        predicate = Q(pk__in=[])
        for field in fields:
            predicate |= Q(**{field: key})
        if every_row(model).filter(predicate).exists():
            return True
    return False


def _private_key_owners():
    """Every kind of row whose unique column names a private file: an import brings a new kind in by its rule."""
    from .unique_values import DEPLOYMENT_GLOBAL_UNIQUE_RULES

    return ("organizations.OrganizationPublicPageAsset",  # never exported, so it has no rule
            *sorted(label for label, rule in DEPLOYMENT_GLOBAL_UNIQUE_RULES if rule == "field:object_key"))


def _occupied(bucket_kind, key):
    from django.db.models import Q
    if _receipt_reserved(bucket_kind, key):
        return True
    reservations = every_row(apps.get_model("makerspaces.StorageQuotaReservation"))
    if reservations.filter(Q(object_key=key) | Q(final_key=key) | Q(staging_key=key)).exists():
        return True  # A source receipt may re-delete this key after tenant purge.
    # The rows of another import's space name its key, also after its files were rolled back.
    if every_row(apps.get_model("tenant_migration.TenantImportObject")).filter(
            bucket_kind=bucket_kind, target_key=key).exists():
        return True
    # A pending or repairing page cleanup will delete this exact key (private page
    # bytes, or a public event cover), so an import must never be handed it.
    if every_row(apps.get_model("makerspaces.PublicPageObjectCleanup")).filter(object_key=key).exists():
        return True
    if bucket_kind == "private":
        # A row reserves its unique key even when its bytes are missing. Allocate
        # here so promotion and imported rows share one key. An expired file travels as a
        # row without bytes, so no import journal names its key either. Removed domain apps
        # have no rows to reserve and must not be imported just to inspect storage.
        for label in _private_key_owners():
            try:
                model = apps.get_model(label)
            except LookupError:
                continue
            if every_row(model).filter(object_key=key).exists():
                return True
    return object_exists(bucket_kind, key)


def _ending(key):
    """The short, plain ending of a stored key: a download takes its type and name from it. Anything else is dropped."""
    _stem, dot, ending = key.rsplit("/", 1)[-1].rpartition(".")
    return f".{ending}" if dot and len(ending) <= 10 and ending.isascii() and ending.isalnum() else ""


def choose_target_key(bucket_kind, source_key, job_id):
    # The evidence INSERT triggers' shared advisory lock is the concurrent backstop.
    if not _occupied(bucket_kind, source_key):
        return source_key, False
    for _attempt in range(16):
        candidate = f"migrated-objects/{job_id}/{uuid.uuid4().hex}{_ending(source_key)}"
        if not _occupied(bucket_kind, candidate):
            return candidate, True
    raise TenantObjectStorageError("Could not allocate a collision-safe target key.")


def delete_object(bucket_kind, object_key):
    if not object_key:
        return
    try:
        delete_all_versions(
            client(), bucket=bucket_name(bucket_kind), key=object_key
        )
    except (ResponseParserError, BotoCoreError, ClientError) as exc:
        raise TenantObjectStorageError(
            f"Could not delete tenant import object {object_key!r}."
        ) from exc


def list_staging_keys(job_id):
    prefix = f"tenant-imports/{job_id}/"
    keys = []
    token = None
    try:
        while True:
            params = {"Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Prefix": prefix}
            if token:
                params["ContinuationToken"] = token
            page = client().list_objects_v2(**params)
            keys.extend(item["Key"] for item in page.get("Contents", ()))
            if not page.get("IsTruncated"):
                return set(keys)
            token = page.get("NextContinuationToken")
    except (ResponseParserError, BotoCoreError, ClientError) as exc:
        raise TenantObjectStorageError(
            f"Could not enumerate staging namespace for import {job_id}."
        ) from exc
