"""Clone copies made before any domain lock: claim, copy, settle.

`claim` commits a storage reservation and only then copies, with no lock held. The caller's short transaction
calls `copy_image` as usual, which converts the reservation and charges the space. A crash between the two
leaves an unconverted reservation: the hourly upload sweep deletes the copy once it expires.
"""
import logging
from pathlib import PurePosixPath
from uuid import uuid4

from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.evidence.storage import StorageUnavailable
from apps.makerspaces import limits, storage_reservations as reservations
from apps.makerspaces.resource_clone import AssetCopies

logger = logging.getLogger(__name__)
CLAIM_SECONDS = 3600


class ClaimedCopies(AssetCopies):
    def __init__(self):
        super().__init__()
        self.claims = {}  # (source, destination prefix) -> (space, storage, key, size)
        self.page_id = None

    def claim(self, makerspace, image, *, storage, bucket, expected_size=None):
        identity = (image.source_key, image.destination_prefix)
        if not image.source_key or identity in self.claims:
            return
        if (not image.source_prefix.endswith("/") or not image.destination_prefix.endswith("/")
                or not image.source_key.startswith(image.source_prefix)
                or not storage.is_safe_object_key(image.source_key)):
            raise ValidationError(gettext("Image is not owned by the source resource."))
        size = storage.object_size(image.source_key)
        if size is None or not 0 < size <= image.max_bytes:
            raise ValidationError(gettext("The source image is missing or too large."))
        if expected_size is not None and size != expected_size:
            raise ValidationError(gettext("The source image metadata does not match its private bytes."))
        if len(self.claims) >= self.maximum or self.total_bytes + size > self.max_total_bytes:
            raise ValidationError(gettext("The clone asset limit was exceeded."))
        key = image.destination_prefix + uuid4().hex + PurePosixPath(image.source_key).suffix
        reservations.reserve(makerspace.pk, key, size, bucket=bucket, staging_key="staging/" + key,
                             ttl=CLAIM_SECONDS)
        self.claims[identity] = (makerspace, storage, key, size)
        self.total_bytes += size
        self.created.append((storage, key))  # before I/O: a timed-out copy may still have made the object
        storage.copy_object(image.source_key, key)
        if storage.object_size(key) != size:
            raise StorageUnavailable("Copied image verification failed.")

    def copy_image(self, makerspace, image, *, storage, journal_page=None):
        if not image.source_key:
            return ""
        claimed = self.claims.get((image.source_key, image.destination_prefix))
        if claimed is None:
            raise ValidationError(gettext("The source image changed. Retry resource preparation."))
        _space, _storage, key, size = claimed
        reservations.convert(makerspace, key, size, "public_image")
        limits.add_storage(makerspace, size)
        return key

    def cleanup(self):
        claims, self.claims, self.created = list(self.claims.values()), {}, []
        for space, storage, key, _size in reversed(claims):
            try:
                if storage.delete_object(key) is True:
                    reservations.release(space, key)
                else:
                    logger.error("clone_asset_cleanup_failed", extra={"object_key": key})
            except Exception:  # noqa: BLE001 -- the unconverted reservation expires and the sweep retries
                logger.exception("clone_asset_cleanup_failed", extra={"object_key": key})
