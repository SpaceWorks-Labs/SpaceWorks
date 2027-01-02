"""Private-bucket storage for machine manuals/SOP documents.

Mirrors apps/warranty/storage.py: same PRIVATE evidence bucket, presign POST/PUT per
STORAGE_PRESIGN_METHOD, TOCTOU-safe finalize, and byte-sniff validation (%PDF- for PDFs,
image magic for images) — stronger than trusting the declared content type.
"""
from contextlib import closing
from dataclasses import dataclass
import logging
import uuid

from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.utils.http import content_disposition_header
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.evidence.storage import StorageUnavailable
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
from apps.storage_clients import s3_client

logger = logging.getLogger(__name__)
PDF_CONTENT_TYPE = "application/pdf"


@dataclass(frozen=True)
class MachineObjectValidationResult:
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


def machine_object_key(makerspace_id, ext):
    safe_ext = str(ext).lower().lstrip(".")
    return f"machines/{makerspace_id}/{uuid.uuid4().hex}.{safe_ext}"


def staging_key(final_key):
    return f"staging/{final_key}"


def assert_machine_object_key_for_makerspace(object_key, makerspace_id):
    if not str(object_key).startswith(f"machines/{makerspace_id}/"):
        raise ValidationError(
            {"object_key": gettext("Machine document key does not belong to this makerspace.")}
        )


def document_key_attached(object_key, makerspace_id):
    from .models import MachineDocument, MachineTypeDocument

    return (
        MachineDocument.objects.filter(machine__makerspace_id=makerspace_id, object_key=object_key).exists()
        or MachineTypeDocument.objects.filter(makerspace_id=makerspace_id, object_key=object_key).exists()
    )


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
    """Return None for confirmed absence, False for a logged provider failure.

    Keep the historical successful return for existing callers and upload cleanup;
    callers releasing quota must distinguish it from the explicit failure result.
    """
    try:
        delete_all_versions(
            _client(), bucket=settings.AWS_STORAGE_BUCKET_NAME, key=object_key
        )
    except (BotoCoreError, ClientError):
        logger.exception("Failed to delete machine document %s.", object_key)
        return False
    return None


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


def document_download_name(object_key, filename):
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    basename = "".join(char for char in basename if char.isprintable()).strip(" .")
    stored_extension = extension_from_name(object_key)
    extension = stored_extension if stored_extension.isascii() and stored_extension.isalnum() else "bin"
    named_extension = extension_from_name(basename)
    if named_extension != extension:
        stem = basename.rsplit(".", 1)[0] if named_extension else basename
        basename = f"{stem or 'document'}.{extension}"
    stem = basename.rsplit(".", 1)[0]
    return f"{stem[:254 - len(extension)]}.{extension}"


def document_attachment_disposition(object_key, filename):
    return content_disposition_header(True, document_download_name(object_key, filename))


def document_download_mime(object_key):
    extension = extension_from_name(object_key)
    if extension in {"jfif", "jpe"}:
        extension = "jpg"
    return STRICT_MIME_BY_EXTENSION.get(extension, "application/octet-stream")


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


def validate_machine_object(object_key):
    size = object_size(object_key)
    if size is None:
        raise ValidationError({"object_key": gettext("Machine document was not found.")})
    if size == 0:
        raise ValidationError({"object_key": gettext("Machine document is empty.")})
    if size > settings.MACHINE_DOC_MAX_BYTES:
        raise ValidationError({"object_key": gettext("Machine document exceeds the size limit.")})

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

    ext = extension_from_name(object_key)
    if stored_content_type:
        stored_content_type = normalise_declared_mime(stored_content_type, ext)
    if not allowed_pair(
        ext,
        stored_content_type,
        settings.MACHINE_DOC_ALLOWED_EXT,
        settings.MACHINE_DOC_ALLOWED_MIME,
    ):
        raise ValidationError(
            {"object_key": gettext("Machine document extension and content type do not match.")},
            code="invalid_document",
        )

    sniffed = sniff_pdf_or_image(data)
    strict_mime = STRICT_MIME_BY_EXTENSION.get(ext)
    if strict_mime or sniffed:
        if not strict_mime or stored_content_type != strict_mime or sniffed != strict_mime:
            raise ValidationError(
                {"object_key": gettext("Machine document content does not match its extension.")},
                code="invalid_document",
            )
        content_type = sniffed
    else:
        if ext == "amf":
            from apps.maker_formats.errors import FormatError
            from apps.maker_formats.range_reader import BytesReader
            from apps.maker_formats.upload_policy import validate_upload

            try:
                validate_upload(BytesReader(data), extension="amf", group="fab-3dprint", subtype="auto",
                                effective_cap=settings.MACHINE_DOC_MAX_BYTES)
            except FormatError as exc:
                raise ValidationError({"object_key": gettext("Machine document signature is invalid.")},
                                      code="invalid_document") from exc
        elif not has_required_signature(ext, data):
            raise ValidationError(
                {"object_key": gettext("Machine document signature is invalid.")},
                code="invalid_document",
            )
        content_type = stored_content_type
    return MachineObjectValidationResult(size=size, content_type=content_type)
