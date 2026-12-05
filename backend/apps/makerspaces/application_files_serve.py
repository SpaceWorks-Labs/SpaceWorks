"""Decision 989: serving one application file as a short-lived signed URL, never a public one.

Both readers (the applicant for their own upload, a reviewer for a request in their scope) go through `signed_link`.
It signs a GET for the FINAL key with `Content-Disposition: attachment` and the server-known type, so a file the
applicant crafted can never render inline under the application's origin, and the link dies in minutes.
"""
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings

from apps.evidence import storage
from apps.makerspaces.models import MembershipApplicationFile as File

LINK_SECONDS = 300
_EXTENSION = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def signed_link(row):
    """{url, expires_in, content_type, size_bytes}. Raises `storage.StorageUnavailable`."""
    if row.state not in (File.State.READY, File.State.ATTACHED):
        raise storage.StorageUnavailable()
    ttl = min(int(settings.EVIDENCE_URL_TTL_SECONDS), LINK_SECONDS)
    name = f"application-file-{row.pk}.{_EXTENSION[row.canonical_mime]}"
    try:
        storage._client()  # verify the private role with the backend identity before signing
        url = storage._public_client().generate_presigned_url(
            "get_object", ExpiresIn=ttl, Params={
                "Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": row.object_key,
                "ResponseContentType": row.canonical_mime,
                "ResponseContentDisposition": f'attachment; filename="{name}"'})
    except (BotoCoreError, ClientError) as exc:
        raise storage.StorageUnavailable from exc
    return {"url": url, "expires_in": ttl, "content_type": row.canonical_mime, "size_bytes": row.actual_bytes}
