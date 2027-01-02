from apps.storage_clients import s3_client
from apps.constants import PRIVATE_NO_STORE

"""Private object-storage operations for completed export archives."""

import logging
import hashlib
from contextlib import closing, contextmanager
from datetime import timedelta

import boto3
import psycopg2
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError
from botocore.parsers import ResponseParserError
from django.conf import settings
from django.db import connections
from django.utils import timezone

from apps.object_storage import delete_all_versions

logger = logging.getLogger(__name__)


class ExportStorageError(RuntimeError):
    pass


@contextmanager
def export_object_lock(object_key, *, blocking=True):
    key = int.from_bytes(hashlib.sha256(object_key.encode()).digest()[:4], signed=True)
    function = "pg_advisory_xact_lock" if blocking else "pg_try_advisory_xact_lock"
    # Keep a lock-only PostgreSQL transaction open during S3 I/O.
    with closing(psycopg2.connect(**connections["default"].get_connection_params())) as connection:
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT {function}(%s, %s)", [734_311, key])
            result = cursor.fetchone()[0]
        yield blocking or bool(result)


def job_deadline(job):
    return job.deadline_at or (job.started_at or job.created_at) + timedelta(
        seconds=settings.DATA_EXPORT_DEADLINE_SECONDS,
    )


def require_running(job):
    from apps.data_export.models import DataExportJob
    from apps.data_export.runner import ExportDeadlineExceeded, ExportIntegrityError

    if job is None or job.status != DataExportJob.Status.RUNNING:
        raise ExportIntegrityError("The claimed export changed state before finalize or upload.")
    if min(job_deadline(job), job.expires_at) <= timezone.now():
        raise ExportDeadlineExceeded("upload", 0)


def _client(*, public=False):
    endpoint = (
        settings.AWS_S3_PUBLIC_ENDPOINT_URL if public else settings.AWS_S3_ENDPOINT_URL
    )
    return s3_client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name=settings.AWS_S3_REGION_NAME,
        config=Config(
            signature_version=settings.AWS_S3_SIGNATURE_VERSION,
            s3={"addressing_style": settings.AWS_S3_ADDRESSING_STYLE},
            read_timeout=60,  # large archives: longer than the default
        ),
    )


def upload_archive(object_key, file_path, content_type="application/zip"):
    from apps.data_export.models import DataExportJob

    with export_object_lock(object_key):
        require_running(DataExportJob.objects.filter(object_key=object_key).first())
        _upload_archive_bytes(object_key, file_path, content_type)


def _upload_archive_bytes(object_key, file_path, content_type):
    try:
        with open(file_path, "rb") as handle:
            _client().upload_fileobj(
                handle,
                settings.AWS_STORAGE_BUCKET_NAME,
                object_key,
                ExtraArgs={"ContentType": content_type},
            )
    except (ResponseParserError, BotoCoreError, ClientError, OSError) as exc:
        raise ExportStorageError("The export archive could not be stored.") from exc


def open_archive(object_key):
    try:
        response = _client().get_object(
            Bucket=settings.AWS_STORAGE_BUCKET_NAME,
            Key=object_key,
        )
        body = response.get("Body") if isinstance(response, dict) else None
        if not callable(getattr(body, "read", None)) or not callable(getattr(body, "close", None)):
            raise ExportStorageError("The export archive could not be opened.")
        return body
    except (ResponseParserError, BotoCoreError, ClientError) as exc:
        raise ExportStorageError("The export archive could not be opened.") from exc


def signed_archive_url(object_key, ttl_seconds):
    """A read-only, browser-facing short-lived S3 signature over a private ZIP."""
    try:
        return _client(public=True).generate_presigned_url(
            "get_object", Params={
                "Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": object_key,
                "ResponseContentDisposition": 'attachment; filename="spaceworks-personal-data.zip"',
                "ResponseCacheControl": PRIVATE_NO_STORE,
            }, ExpiresIn=ttl_seconds,
        )
    except (ResponseParserError, BotoCoreError, ClientError) as exc:
        raise ExportStorageError("The personal export download could not be signed.") from exc


def object_size(object_key):
    try:
        response = _client().head_object(
            Bucket=settings.AWS_STORAGE_BUCKET_NAME,
            Key=object_key,
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if code in {"404", "NoSuchKey", "NotFound"} or status == 404:
            return None
        raise ExportStorageError("The export archive could not be sized.") from exc
    except (BotoCoreError, ResponseParserError) as exc:
        raise ExportStorageError("The export archive could not be sized.") from exc
    size = response.get("ContentLength") if isinstance(response, dict) else None
    if type(size) is not int or size < 0:
        raise ExportStorageError("The export archive could not be sized.")
    return size


def delete_object(object_key):
    """Return True only when the bucket accepted deletion (missing is also success)."""
    if not object_key:
        return True
    try:
        delete_all_versions(
            _client(), bucket=settings.AWS_STORAGE_BUCKET_NAME, key=object_key
        )
        return True
    except (ResponseParserError, BotoCoreError, ClientError):
        logger.exception("data_export_archive_delete_failed", extra={"object_key": object_key})
        return False


def delete_failed_upload(object_key):
    with export_object_lock(object_key, blocking=False) as acquired:
        return acquired and delete_object(object_key)
