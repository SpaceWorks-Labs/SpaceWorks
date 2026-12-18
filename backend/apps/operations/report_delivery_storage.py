"""Private-bucket storage for scheduled and prepared report files.

Reuses the evidence bucket client the same way member-card photos do: one private bucket,
keys namespaced by makerspace or deployment. Scheduled reports use signed URLs and
prepared exports stream through authenticated, owner-scoped downloads.
"""

import uuid

from botocore.exceptions import BotoCoreError, ClientError
from botocore.parsers import ResponseParserError
from django.utils.http import content_disposition_header
from django.conf import settings

from apps.evidence import storage
from apps.evidence.storage import StorageUnavailable
from apps.operations.report_exports import XLSX_CONTENT_TYPE
from apps.constants import PRIVATE_NO_STORE

CONTENT_TYPES = {"csv": "text/csv", "xlsx": XLSX_CONTENT_TYPE, "pdf": "application/pdf"}


def report_object_key(makerspace_id, report_key, fmt):
    scope = "deployment" if makerspace_id is None else makerspace_id
    return f"reports/{scope}/{report_key}/{uuid.uuid4().hex}.{fmt}"


def store_report_object(object_key, payload, fmt):
    try:
        storage._client().put_object(
            Bucket=settings.AWS_STORAGE_BUCKET_NAME,
            Key=object_key,
            Body=payload,
            ContentType=CONTENT_TYPES[fmt],
        )
    except (BotoCoreError, ClientError, ResponseParserError) as exc:
        raise StorageUnavailable from exc


def store_report_stream(object_key, file, fmt):
    try:
        storage._client().upload_fileobj(
            file, settings.AWS_STORAGE_BUCKET_NAME, object_key, ExtraArgs={"ContentType": CONTENT_TYPES[fmt]},
        )
    except (BotoCoreError, ClientError, ResponseParserError, OSError) as exc:
        raise StorageUnavailable from exc


def open_report_stream(object_key):
    try:
        body = storage._client().get_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=object_key)["Body"]
    except (BotoCoreError, ClientError, ResponseParserError, KeyError) as exc:
        raise StorageUnavailable from exc
    if not callable(getattr(body, "read", None)) or not callable(getattr(body, "close", None)):
        raise StorageUnavailable()
    return body


def signed_download_url(object_key, report_date):
    prefix, _, basename = object_key.rpartition("/")
    report_key = prefix.rsplit("/", 1)[-1] or "report"
    fmt = basename.rpartition(".")[2]
    filename = f"{report_key}-{report_date:%Y%m%d}.{fmt}"
    content_type = CONTENT_TYPES.get(fmt, "application/octet-stream")
    try:
        return storage._public_client().generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": object_key,
                    "ResponseContentDisposition": content_disposition_header(True, filename),
                    "ResponseCacheControl": PRIVATE_NO_STORE,
                    "ResponseContentType": content_type},
            ExpiresIn=settings.REPORT_DELIVERY_URL_TTL_SECONDS,
        )
    except (BotoCoreError, ClientError, ResponseParserError) as exc:
        raise StorageUnavailable from exc


def delete_report_object(object_key):
    """Report cleanup success so an expired delivery can retry a failed delete."""
    try:
        storage.delete_object_strict(object_key)
    except StorageUnavailable:
        return False
    return True
