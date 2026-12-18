from django.utils.translation import gettext
from apps.storage_clients import s3_client
from dataclasses import dataclass
import logging
import uuid

from contextlib import closing

from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from rest_framework.exceptions import ValidationError

from apps.evidence.storage import StorageUnavailable
from apps.machines.storage import document_attachment_disposition, document_download_mime
from apps.maker_file_formats import (
    ALLOWED_EXTENSIONS_BY_MIME,
    STRICT_MIME_BY_EXTENSION,
    allowed_pair,
    extension_from_name,
    has_required_signature,
    sniff_pdf_or_image,
)
from apps.maker_formats import normalise_declared_mime
from apps.object_storage import delete_all_versions


logger = logging.getLogger(__name__)
PDF_CONTENT_TYPE = "application/pdf"


@dataclass(frozen=True)
class LogDocumentValidationResult:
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


def log_document_object_key(makerspace_id, machine_id, ext):
    safe_ext = str(ext).lower().lstrip(".")
    if safe_ext not in _allowed_extensions():
        raise ValidationError({"extension": gettext("Unsupported maintenance document type.")})
    return (
        f"machines/{makerspace_id}/{machine_id}/logs/"
        f"{uuid.uuid4().hex}.{safe_ext}"
    )


def staging_key(final_key):
    return f"staging/{final_key}"


def assert_log_document_object_key(object_key, makerspace_id, machine_id):
    prefix = f"machines/{makerspace_id}/{machine_id}/logs/"
    if not str(object_key).startswith(prefix):
        raise ValidationError(
            {"object_key": gettext("Maintenance document key does not belong to this machine.")}
        )
    suffix = str(object_key)[len(prefix):]
    if not suffix or "/" in suffix or _extension(object_key) not in _allowed_extensions():
        raise ValidationError({"object_key": gettext("Invalid maintenance document key.")})


def canonical_mime(content_type, filename):
    return normalise_declared_mime(content_type, extension_from_name(filename)) or "application/octet-stream"


def ext_for(content_type, filename):
    content_type = canonical_mime(content_type, filename)
    ext = extension_from_name(filename)
    if not allowed_pair(
        ext,
        content_type,
        settings.MACHINE_DOC_ALLOWED_EXT,
        settings.MACHINE_DOC_ALLOWED_MIME,
    ):
        raise ValidationError({"filename": gettext("Unsupported document extension or content type.")})
    return ext


from apps.makerspaces.storage_reservations import reserved_presign


@reserved_presign("MACHINE_DOC_MAX_BYTES", public=False)
def presigned_upload(object_key, content_type, *, exact_bytes=None):
    from apps.private_uploads import presign as shared_presign
    import sys
    try:
        return shared_presign(sys.modules[__name__], object_key, content_type, settings.MACHINE_DOC_MAX_BYTES, exact_bytes=exact_bytes)
    except (BotoCoreError, ClientError) as exc:
        raise StorageUnavailable from exc


def delete_object(object_key):
    try:
        delete_all_versions(
            _client(), bucket=settings.AWS_STORAGE_BUCKET_NAME, key=object_key
        )
    except (BotoCoreError, ClientError):
        logger.exception("Failed to delete maintenance document %s.", object_key)


def cleanup_upload(object_key):
    delete_object(object_key)
    delete_object(staging_key(object_key))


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


def finalize_upload(object_key):
    if getattr(settings, "STORAGE_CAPABILITIES_FILE", ""):
        import sys
        from apps.private_uploads import finalize
        return finalize(sys.modules[__name__], object_key, settings.MACHINE_DOC_MAX_BYTES)
    final_size = object_size(object_key)
    if final_size is not None:
        delete_object(staging_key(object_key))
        return final_size
    source = staging_key(object_key)
    size = object_size(source)
    if size is None or not (1 <= size <= settings.MACHINE_DOC_MAX_BYTES):
        return size
    try:
        import sys
        from apps.private_uploads import legacy_promote
        legacy_promote(sys.modules[__name__], source, object_key, settings.MACHINE_DOC_MAX_BYTES)
    except (BotoCoreError, ClientError) as exc:
        raise StorageUnavailable from exc
    delete_object(source)
    return object_size(object_key)


def validate_log_document_object(object_key):
    size = object_size(object_key)
    if size is None:
        raise ValidationError({"object_key": gettext("Maintenance document was not found.")})
    if size == 0:
        raise ValidationError({"object_key": gettext("Maintenance document is empty.")})
    if size > settings.MACHINE_DOC_MAX_BYTES:
        raise ValidationError({"object_key": gettext("Maintenance document exceeds the size limit.")})
    try:
        response = _client().get_object(
            Bucket=settings.AWS_STORAGE_BUCKET_NAME,
            Key=object_key,
        )
        with closing(response["Body"]) as body:
            data = body.read(settings.MACHINE_DOC_MAX_BYTES)
        stored_content_type = str(response.get("ContentType", "")).lower()
    except (BotoCoreError, ClientError, OSError) as exc:
        raise StorageUnavailable from exc

    ext = _extension(object_key)
    if stored_content_type:
        stored_content_type = normalise_declared_mime(stored_content_type, ext)
    if not allowed_pair(
        ext,
        stored_content_type,
        settings.MACHINE_DOC_ALLOWED_EXT,
        settings.MACHINE_DOC_ALLOWED_MIME,
    ):
        raise ValidationError(
            {"object_key": gettext("Maintenance document extension and content type do not match.")},
            code="invalid_document",
        )

    sniffed = sniff_pdf_or_image(data)
    strict_mime = STRICT_MIME_BY_EXTENSION.get(ext)
    if strict_mime or sniffed:
        if not strict_mime or stored_content_type != strict_mime or sniffed != strict_mime:
            raise ValidationError(
                {"object_key": gettext("Maintenance document content does not match its extension.")},
                code="invalid_document",
            )
        content_type = sniffed
    else:
        if not has_required_signature(ext, data):
            raise ValidationError(
                {"object_key": gettext("Maintenance document signature is invalid.")},
                code="invalid_document",
            )
        content_type = stored_content_type
    return LogDocumentValidationResult(size=size, content_type=content_type)


def presigned_get_url(object_key, *, filename=None):
    params = {"Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": object_key}
    if filename is not None:
        params["ResponseContentDisposition"] = document_attachment_disposition(object_key, filename)
        params["ResponseContentType"] = document_download_mime(object_key)
    try:
        return _public_client().generate_presigned_url(
            "get_object",
            Params=params,
            ExpiresIn=settings.EVIDENCE_URL_TTL_SECONDS,
        )
    except (BotoCoreError, ClientError) as exc:
        raise StorageUnavailable from exc


def _extension(object_key):
    return extension_from_name(object_key)


def _allowed_extensions():
    return {
        ext
        for mime, extensions in ALLOWED_EXTENSIONS_BY_MIME.items()
        if mime in set(settings.MACHINE_DOC_ALLOWED_MIME)
        for ext in extensions
        if ext in set(settings.MACHINE_DOC_ALLOWED_EXT)
    }
