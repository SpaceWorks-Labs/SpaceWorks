"""Remove profile photo uploads that were presigned and never finalised (B11 S1).

No row records a staging upload, and the account namespace is outside every tenant budget, so only
the bucket itself can say what was left behind. A presign lasts minutes; a day is well past it.
"""
import logging
import re
from datetime import timedelta

from django.conf import settings

from apps.evidence import storage
from apps.operations.cloud_jobs import bounded

logger = logging.getLogger(__name__)
_PREFIX = "staging/account/"
# Only profile photos: other account objects are still read from staging until promoted.
_PHOTO = re.compile(r"^staging/account/\d+/profile/[^/]+$")
KEEP_FOR = timedelta(days=1)


def sweep_staged_profile_uploads(now):
    removed, limit = 0, bounded.rows(500, heavy=True)
    try:
        pages = storage._client().get_paginator("list_objects_v2").paginate(
            Bucket=settings.AWS_STORAGE_BUCKET_NAME, Prefix=_PREFIX)
        for page in pages:
            for found in page.get("Contents", []):
                if removed >= limit:
                    return removed
                if _PHOTO.match(found["Key"]) and found["LastModified"] < now - KEEP_FOR:
                    removed += bool(storage.delete_object(found["Key"]))
    except Exception:
        logger.warning("staged_profile_upload_sweep_failed", exc_info=True)
    return removed
