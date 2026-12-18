from django.utils.translation import gettext
from apps.storage_clients import s3_client
from dataclasses import dataclass
import logging
import uuid

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError
from botocore.parsers import ResponseParserError
from django.conf import settings
from rest_framework.exceptions import ValidationError

from apps.evidence.image_validation import image_mime_from_bytes
from apps.evidence.storage import StorageUnavailable
from apps.maker_formats.legacy import extension_from_name
from apps.maker_formats import normalise_declared_mime
from apps.object_storage import delete_all_versions


logger = logging.getLogger(__name__)
PDF_CONTENT_TYPE = "application/pdf"
ALLOWED_EXTENSIONS_BY_MIME = {
    PDF_CONTENT_TYPE: {"pdf"},
    "image/jpeg": {"jpg", "jpeg", "jfif", "jpe"},
    "image/png": {"png"},
    "image/webp": {"webp"},
}


@dataclass(frozen=True)
class ReceiptObjectValidationResult:
    size: int
    content_type: str


def _s3_client(endpoint_url):
    return s3_client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name=settings.AWS_S3_REGION_NAME,
        config=Config(
            signature_version=settings.AWS_S3_SIGNATURE_VERSION,
            s3={"addressing_style": settings.AWS_S3_ADDRESSING_STYLE},
        ),
    )


def _client():
    return _s3_client(settings.AWS_S3_ENDPOINT_URL)


def _public_client():
    return _s3_client(settings.AWS_S3_PUBLIC_ENDPOINT_URL)


def receipt_object_key(makerspace_id, ext, *, item_id=None):
    safe_ext = str(ext).lower().lstrip(".")
    folder = f"purchase/{item_id}/" if item_id is not None and getattr(settings, "BOUND_DOCUMENT_UPLOAD_KEYS", False) else ""
    return f"procurement/{makerspace_id}/{folder}{uuid.uuid4().hex}.{safe_ext}"


def staging_key(final_key):
    return f"staging/{final_key}"


def assert_receipt_object_key_for_makerspace(object_key, makerspace_id):
    if not str(object_key).startswith(f"procurement/{makerspace_id}/"):
        raise ValidationError(
            {"object_key": gettext("Receipt key does not belong to this makerspace.")}
        )


def assert_receipt_object_key_for_item(item, object_key):
    from apps.procurement.models import ToBuyReceipt

    assert_receipt_object_key_for_makerspace(object_key, item.makerspace_id)
    relative_key = str(object_key).removeprefix(f"procurement/{item.makerspace_id}/")
    if relative_key.startswith("purchase/") or getattr(settings, "BOUND_DOCUMENT_UPLOAD_KEYS", False):
        prefix = f"purchase/{item.pk}/"
        filename = relative_key.removeprefix(prefix)
        if filename == relative_key or not filename or "/" in filename:
            raise ValidationError({"object_key": gettext("Receipt key does not belong to this purchase.")})
    if ToBuyReceipt.objects.filter(object_key=object_key).exists():
        raise ValidationError({"object_key": gettext("This receipt is already attached.")})


def canonical_mime(content_type, filename):
    value = str(content_type or "").strip().lower()
    if value in {"", "application/octet-stream"}:
        value = ""
    if value == "application/x-pdf":
        value = PDF_CONTENT_TYPE
    return normalise_declared_mime(value, extension_from_name(filename))


def ext_for(content_type, filename):
    content_type = canonical_mime(content_type, filename)
    allowed_mime = set(settings.PROCUREMENT_RECEIPT_ALLOWED_MIME)
    allowed_exts = ALLOWED_EXTENSIONS_BY_MIME.get(content_type)
    if content_type not in allowed_mime or not allowed_exts:
        raise ValidationError({"content_type": gettext("Unsupported receipt document type.")})

    safe_name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    ext = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
    if ext not in allowed_exts:
        raise ValidationError(
            {"filename": gettext("Filename extension does not match the content type.")}
        )
    return ext


from apps.makerspaces.storage_reservations import reserved_presign


@reserved_presign("PROCUREMENT_RECEIPT_MAX_BYTES", public=False)
def presigned_upload(object_key, content_type, *, exact_bytes=None):
    from apps.private_uploads import presign as shared_presign
    import sys
    try:
        return shared_presign(sys.modules[__name__], object_key, content_type, settings.PROCUREMENT_RECEIPT_MAX_BYTES, exact_bytes=exact_bytes)
    except (BotoCoreError, ClientError) as exc:
        raise StorageUnavailable from exc


def delete_object(object_key):
    try:
        result = delete_all_versions(
            _client(), bucket=settings.AWS_STORAGE_BUCKET_NAME, key=object_key
        )
        return result.absence_confirmed
    except (BotoCoreError, ClientError):
        logger.exception("Failed to delete procurement receipt %s.", object_key)
        return False


def copy_object(source_key, dest_key):
    try:
        _client().copy_object(
            Bucket=settings.AWS_STORAGE_BUCKET_NAME,
            CopySource={"Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": source_key},
            Key=dest_key,
        )
    except (BotoCoreError, ClientError) as exc:
        raise StorageUnavailable from exc


def object_size(object_key):
    try:
        response = _client().head_object(
            Bucket=settings.AWS_STORAGE_BUCKET_NAME,
            Key=object_key,
        )
    except ClientError as exc:
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        code = exc.response.get("Error", {}).get("Code")
        if status == 404 or code in {"404", "NoSuchKey", "NotFound"}:
            return None
        raise StorageUnavailable from exc
    except BotoCoreError as exc:
        raise StorageUnavailable from exc
    return int(response["ContentLength"])


def finalize_upload(object_key, max_bytes):
    if getattr(settings, "STORAGE_CAPABILITIES_FILE", ""):
        import sys
        from apps.private_uploads import finalize
        return finalize(sys.modules[__name__], object_key, max_bytes)
    final_size = object_size(object_key)
    if final_size is not None:
        delete_object(staging_key(object_key))
        return final_size

    upload_staging_key = staging_key(object_key)
    size = object_size(upload_staging_key)
    if size is None:
        return None
    if not (1 <= size <= max_bytes):
        return size

    import sys
    from apps.private_uploads import legacy_promote
    legacy_promote(sys.modules[__name__], upload_staging_key, object_key, max_bytes)
    delete_object(upload_staging_key)
    final_size = object_size(object_key)
    if final_size is None or not (1 <= final_size <= max_bytes):
        delete_object(object_key)
    return final_size


def finalize_receipt_upload(item, object_key):
    assert_receipt_object_key_for_item(item, object_key)
    size = finalize_upload(object_key, settings.PROCUREMENT_RECEIPT_MAX_BYTES)
    _validate_receipt_size(size)
    return validate_receipt_object(object_key)


def presigned_get_url(object_key, *, filename="procurement-receipt"):
    from apps.machines.storage import document_attachment_disposition, document_download_mime

    try:
        return _public_client().generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": object_key,
                    "ResponseContentDisposition": document_attachment_disposition(object_key, filename),
                    "ResponseContentType": document_download_mime(object_key)},
            ExpiresIn=settings.EVIDENCE_URL_TTL_SECONDS,
        )
    except (BotoCoreError, ClientError) as exc:
        raise StorageUnavailable from exc


def _validate_receipt_size(size):
    if size is None:
        raise ValidationError({"object_key": gettext("Receipt document was not found.")})
    if size == 0:
        raise ValidationError({"object_key": gettext("Receipt document is empty.")})
    if size > settings.PROCUREMENT_RECEIPT_MAX_BYTES:
        raise ValidationError({"object_key": gettext("Receipt document exceeds the size limit.")})


def validate_receipt_object(object_key):
    size = object_size(object_key)
    _validate_receipt_size(size)
    try:
        response = _client().get_object(
            Bucket=settings.AWS_STORAGE_BUCKET_NAME,
            Key=object_key,
        )
        body = response["Body"]
        try:
            data = body.read(settings.PROCUREMENT_RECEIPT_MAX_BYTES + 1)
        finally:
            if close := getattr(body, "close", None):
                close()
    except (BotoCoreError, ClientError, OSError, ResponseParserError) as exc:
        raise StorageUnavailable from exc

    _validate_receipt_size(len(data))
    content_type = PDF_CONTENT_TYPE if b"%PDF-" in data[:1024] else None
    if content_type is None:
        image_type = image_mime_from_bytes(data)
        if image_type and image_type.startswith("image/"):
            content_type = image_type
    declared = response.get("ContentType")
    if (content_type not in settings.PROCUREMENT_RECEIPT_ALLOWED_MIME
            or extension_from_name(object_key) not in ALLOWED_EXTENSIONS_BY_MIME.get(content_type, ())
            or (declared and canonical_mime(declared, object_key) != content_type)):
        raise ValidationError(
            {"object_key": gettext("Receipt document is not a valid PDF or image.")},
            code="invalid_document",
        )
    return ReceiptObjectValidationResult(size=size, content_type=content_type)
