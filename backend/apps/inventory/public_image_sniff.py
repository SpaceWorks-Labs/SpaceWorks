from apps.storage_clients import s3_client
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError
from botocore.parsers import ResponseParserError
from django.conf import settings

from apps.evidence.image_validation import image_mime_from_bytes as image_mime_from_bytes
from apps.evidence.storage import StorageUnavailable


def _client():
    return s3_client(
        "s3",
        endpoint_url=settings.AWS_S3_ENDPOINT_URL,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name=settings.AWS_S3_REGION_NAME,
        config=Config(
            signature_version=settings.AWS_S3_SIGNATURE_VERSION,
            s3={"addressing_style": settings.AWS_S3_ADDRESSING_STYLE},
        ),
    )


def sniff_is_valid_image(object_key):
    from .public_image_promotion import _snapshot
    from .public_image_storage import FinalizeResult

    try:
        result, _, _ = _snapshot(_client(), object_key, FinalizeResult)
    except (BotoCoreError, ClientError, OSError, ResponseParserError) as exc:
        raise StorageUnavailable from exc
    return result.status == "ok"
