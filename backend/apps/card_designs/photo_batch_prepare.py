"""The storage work of a batch chunk, done before any lock: read each staged photo, store its final copy and drop
the source. A photo with a reservation keeps its claimed final key, so a chunk that could not attach (lock busy,
crash) reads that copy next time; the reservation's expiry removes it if nothing ever does."""
import logging
from types import SimpleNamespace

from apps.tenant_migration.gate_runtime import boundary_tenant_write

from .images import normalise
from .models_cutout import CardPhotoBatch, CardPhotoBatchItem
from .photo_batch import ATTACH
from .photo_batch_files import consume_file
from .storage import get_bytes, put_bytes
from .stored_photo import store_new_photo

logger = logging.getLogger(__name__)


def prepare_chunk(batch_id, space_id, size):
    """-> {item pk: (final key, png) or an error code} for the next photos of an applying batch."""
    items = list(CardPhotoBatchItem.objects.filter(
        batch_id=batch_id, batch__state=CardPhotoBatch.State.APPLYING, state="pending").order_by("position")[:size])
    wanted = [item for item in items if item.decision in ATTACH and item.holder_id]
    if not wanted:
        return {}
    kind = CardPhotoBatch.objects.filter(pk=batch_id).values_list("kind", flat=True).first()
    prepared = {}
    with boundary_tenant_write(space_id):
        for item in wanted:
            try:
                prepared[item.pk] = _store(kind, space_id, item.file_key)
            except Exception:
                logger.exception("photo_batch_item_failed")
                prepared[item.pk] = "apply_failed"
    return prepared


def _store(kind, space_id, source):
    from apps.makerspaces.models_storage_reservations import StorageQuotaReservation

    if not source:
        return "photo_missing"
    claim = StorageQuotaReservation.objects.filter(object_key=source).first()
    durable = bool(claim and claim.final_key != source and not (claim.released or claim.cleaning or claim.converted))
    if durable:
        key = claim.final_key
    elif kind == "event_card":
        from .photos import final_key
        key = final_key(SimpleNamespace(makerspace_id=space_id))
    else:
        from apps.makerspaces.member_card_storage import _final_key
        key = _final_key(space_id)
    data = get_bytes(source) or (get_bytes(key) if durable else None)
    if not data:
        return "photo_missing"
    if not durable:  # the source stays until the chunk commits
        return store_new_photo(data, key, space_id)
    png = normalise(data, max_edge=1200, keep_alpha=False)[0]
    put_bytes(key, png, "image/png")
    consume_file(source)  # the quota moves to the final copy, so the source must be gone before it does
    return key, png
