"""Upload design artwork: backgrounds and image layers (<= 8 MB) and watermarks (<= 5 MB).

Presign -> the browser uploads to `staging/<final>` -> finalise reads it back, sniffs
and re-encodes it server-side (metadata stripped, bounded size), writes the final key
and charges storage. The final key is never client-writable (Hard Rule).
"""
from django.utils.translation import gettext
import hashlib
import uuid

from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.makerspaces.limits import charge_upload, check_upload_headroom, check_upload_size

from .images import ALLOWED, normalise
from .models import CardDesignAsset
from .storage import discard_staging_on_commit, presign_staging, put_bytes, take_staging

LIMITS = {"background": 8 * 1024 * 1024, "image": 8 * 1024 * 1024, "watermark": 5 * 1024 * 1024}
EDGES = {"background": 2400, "image": 2400, "watermark": 1200}


@transaction.atomic
def presign(actor, makerspace, kind, content_type, size=None):
    if kind not in LIMITS or content_type not in ALLOWED:
        raise ValidationError({"content_type": gettext("Upload a PNG, JPEG or WebP image.")})
    makerspace = lock_makerspace(makerspace.pk, role="write", no_key=True)
    check_upload_headroom(makerspace)
    asset_id = uuid.uuid4()
    row = CardDesignAsset.objects.create(asset_id=asset_id, makerspace=makerspace, kind=kind,
                                         object_key=f"card-assets/{makerspace.pk}/{asset_id.hex}",
                                         content_type=content_type, uploaded_by=actor)
    return {"asset_id": str(asset_id), **presign_staging(row.object_key, content_type, LIMITS[kind], **({"exact_bytes": size} if size is not None else {}))}


def finalize(actor, makerspace, asset_id):
    """Storage runs with no row lock: write under the per-key fence, then lock, check again and attach."""
    from apps.makerspaces.storage_reservations import object_operation
    from apps.tenant_migration.gate_runtime import assert_write_allowed, boundary_tenant_write

    from .stored_photo import claim_space_key
    rows = CardDesignAsset.objects.filter(makerspace_id=makerspace.pk, asset_id=asset_id)
    row = rows.first()
    if row is None:
        raise NotFound()
    with object_operation(row.object_key), boundary_tenant_write(makerspace.pk):
        assert_write_allowed(makerspace.pk)
        row = rows.first()  # a double submit waited for the fence: the first one may have finished it
        if row is None:
            raise NotFound()
        if row.ready:
            return row
        data = take_staging(row.object_key, LIMITS[row.kind])
        if data is None:
            raise ValidationError({"asset_id": gettext("Upload not found; upload the image first.")})
        check_upload_size(makerspace, len(data))
        prepared = normalise(data, max_edge=EDGES[row.kind])
        claim_space_key(makerspace.pk, row.object_key)  # until the row is ready the released-file sweep owns the key
        put_bytes(row.object_key, prepared[0], "image/png")
        return _attach(actor, makerspace, asset_id, prepared)


def _attach(actor, makerspace, asset_id, prepared):
    from .stored_photo import keep_photo
    png, width, height, mean = prepared
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write", no_key=True)
        row = CardDesignAsset.objects.select_for_update().filter(makerspace=makerspace, asset_id=asset_id).first()
        if row is None:
            raise NotFound()
        if row.ready:
            return row
        charge_upload(makerspace, len(png), object_key=row.object_key)
        keep_photo(row.object_key)
        row.content_type, row.size_bytes, row.sha256 = "image/png", len(png), hashlib.sha256(png).hexdigest()
        row.width_px, row.height_px, row.mean_colour, row.ready = width, height, mean, True
        row.save(update_fields=["content_type", "size_bytes", "sha256", "width_px", "height_px", "mean_colour",
                                "ready"])
        if row.kind == "watermark":
            audit.record(actor, "card_design.watermark_updated", makerspace=makerspace, target=row,
                         meta={"kind": row.kind, "asset_id": str(row.asset_id), "size_bytes": row.size_bytes})
        elif row.kind == "background":
            audit.record(actor, "card_design.background_updated", makerspace=makerspace, target=row,
                         meta={"kind": row.kind, "asset_id": str(row.asset_id), "size_bytes": row.size_bytes})
        else:
            audit.record(actor, "card_design.image_uploaded", makerspace=makerspace, target=row,
                         meta={"kind": row.kind, "asset_id": str(row.asset_id), "size_bytes": row.size_bytes})
        discard_staging_on_commit(row.object_key)
    return row


def read(makerspace, asset_id):
    """Bytes for the designer canvas (staff only, same space)."""
    from .storage import read_optional
    row = CardDesignAsset.objects.filter(makerspace=makerspace, asset_id=asset_id, ready=True).first()
    if row is None:
        raise NotFound()
    data = read_optional(row.object_key)
    if data is None:
        raise NotFound()
    return data
