"""Template files (SPEC section 10): export a space template to JSON with its images, import one into a space.

Format `{format: "spaceworks.card-template", format_version: 1, name, description, kind, domain_hint, document, assets}`.
In the file, asset ids are `ref:<n>` and `assets` carries each image as base64 (<= 6 MB in total). Import re-creates every
image through the normal pipeline (re-encoded, storage charged, private bucket), remaps the ids and validates the
document like any save. A file from a newer format version is refused; unknown keys are refused.
"""
import base64
import binascii
import hashlib
import json
import uuid
from copy import deepcopy

from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspaces

from . import designs
from .images import ALLOWED, normalise
from .layout import MAX_BYTES, asset_ids
from .models import CardDesignAsset
from .storage import delete_quietly, put_bytes, read_optional
from .templates import LIMIT_KEY, _save

FORMAT = "spaceworks.card-template"
FORMAT_VERSION = 1
MAX_ASSETS = 12
MAX_TOTAL_BYTES = 6 * 1024 * 1024
KEYS = {"format", "format_version", "name", "description", "kind", "domain_hint", "document", "assets"}


def _map_ids(document, mapping):
    """Replace every asset id in a document through `mapping` (a copy)."""
    result = deepcopy(document)
    if result.get("watermark", {}).get("asset_id"):
        result["watermark"]["asset_id"] = mapping[result["watermark"]["asset_id"]]
    for side in ("front", "back"):
        background = result[side]["background"]
        if background.get("kind") == "image":
            background["asset_id"] = mapping[background["asset_id"]]
        for layer in result[side]["layers"]:
            if layer["kind"] == "image":
                layer["asset_id"] = mapping[layer["asset_id"]]
    return result


def export_file(space, row):
    ids = sorted(asset_ids(row.document))
    refs = {asset_id: f"ref:{index}" for index, asset_id in enumerate(ids, 1)}
    rows = {str(item.asset_id): item for item in CardDesignAsset.objects.filter(
        makerspace=space, asset_id__in=ids, ready=True)}
    files, total = [], 0
    for asset_id in ids:
        item = rows.get(asset_id)
        data = read_optional(item.object_key) if item else None
        if not data:
            raise ValidationError({"detail": gettext("An image in this template is missing, so it cannot be exported.")})
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise ValidationError({"detail": gettext("This template's images are too large to export (6 MB).")})
        files.append({"ref": refs[asset_id], "kind": item.kind, "content_type": item.content_type,
                      "data_base64": base64.b64encode(data).decode("ascii")})
    return {"format": FORMAT, "format_version": FORMAT_VERSION, "name": row.name, "description": row.description,
            "kind": row.kind, "domain_hint": row.domain_hint, "document": _map_ids(row.document, refs),
            "assets": files}


def _prepared(space, kind, data):
    """One image re-encoded like an upload, with its new id and key. No row and no storage."""
    png, width, height, mean = normalise(data, max_edge=2400)
    asset_id = uuid.uuid4()
    key = f"card-assets/{space.pk}/{asset_id.hex}"
    return {"asset_id": asset_id, "kind": kind, "key": key, "png": png, "size": (width, height), "mean": mean}


def _prepare_asset(actor, space, image):
    """The ready, private design asset ROW of a prepared image. Its bytes are the caller's to store."""
    png, (width, height) = image["png"], image["size"]
    CardDesignAsset.objects.create(asset_id=image["asset_id"], makerspace=space, kind=image["kind"], object_key=image["key"],
                                   content_type="image/png", size_bytes=len(png),
                                   sha256=hashlib.sha256(png).hexdigest(), width_px=width, height_px=height,
                                   mean_colour=image["mean"], ready=True, uploaded_by=actor)
    return str(image["asset_id"])


def _store(space, pending, *, charge=True):
    """Charge, then write every prepared image; on any failure delete what was written and re-raise."""
    from apps.makerspaces.limits_usage import add_storage
    if charge:
        add_storage(space, sum(len(png) for _key, png in pending))
    written = []
    try:
        for key, png in pending:
            written.append(key)  # A failed PUT response can still leave the object behind.
            put_bytes(key, png, "image/png")
    except Exception:
        for key in written:
            delete_quietly(key)
        raise


def _create_asset(actor, space, kind, data):
    """Prepare and store one image at once; for a single asset made outside an import."""
    image = _prepared(space, kind, data)
    asset_id = _prepare_asset(actor, space, image)
    _store(space, [(image["key"], image["png"])])
    return asset_id


def _check_file(value):
    if not isinstance(value, dict) or set(value) - KEYS or value.get("format") != FORMAT:
        raise ValidationError({"file": gettext("This is not a Space Works template file.")})
    version = value.get("format_version")
    if type(version) is not int or version < 1:
        raise ValidationError({"file": gettext("This template file has no valid version.")})
    if version > FORMAT_VERSION:
        raise ValidationError({"file": gettext("This template file is from a newer version of Space Works.")})
    files = value.get("assets", [])
    if not isinstance(files, list) or len(files) > MAX_ASSETS or not isinstance(value.get("document"), dict):
        raise ValidationError({"file": gettext("This template file is damaged.")})
    if len(json.dumps(value["document"], separators=(",", ":"))) > MAX_BYTES:
        raise ValidationError({"file": gettext("The design is larger than 256 KB.")})
    return files


def _images(space, files):
    """The file's images by their `ref`, checked and re-encoded."""
    images, total = {}, 0
    for item in files:
        if (not isinstance(item, dict) or set(item) - {"ref", "kind", "content_type", "data_base64"}
                or not isinstance(item.get("ref"), str) or item["ref"] in images
                or not isinstance(item.get("content_type"), str) or item["content_type"] not in ALLOWED
                or item.get("kind") not in ("background", "image", "watermark")):
            raise ValidationError({"file": gettext("An image in this template file is not valid.")})
        try:
            data = base64.b64decode(item["data_base64"], validate=True)
        except (binascii.Error, TypeError, ValueError, KeyError):
            raise ValidationError({"file": gettext("An image in this template file is damaged.")}) from None
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise ValidationError({"file": gettext("The images in this template file are too large (6 MB).")})
        images[item["ref"]] = _prepared(space, item["kind"], data)
    return images


def import_file(actor, space, value):
    """The rows are written twice: first as a trial that is undone, so a refused file leaves nothing in storage
    (M12); then for good, after the images are stored. No image is written while the space is locked, so a slow
    storage does not hold up everybody else in it."""
    from apps.makerspaces.limits_usage import add_storage
    from apps.managed_hosting.extra_quotas import check_extra_quota_locked

    from .stored_photo import claim_space_key, keep_photo
    images = _images(space, _check_file(value))
    pending = [(image["key"], image["png"]) for image in images.values()]

    def write():
        check_extra_quota_locked(space, LIMIT_KEY)
        lock_makerspaces((space.pk,), role="write", serialize=True)
        row = _import_rows(actor, space, value, images)
        add_storage(space, sum(len(png) for _key, png in pending))
        return row

    with transaction.atomic():
        write()
        transaction.set_rollback(True)
    for key, _png in pending:
        claim_space_key(space.pk, key)  # until a row names it, the released-file sweep owns the key
    _store(space, pending, charge=False)
    # Refused now, e.g. somebody took the last free template: the sweep deletes the images. Not here: an error may also
    # come after the commit, when the template already names them.
    with transaction.atomic():
        row = write()
        for key, _png in pending:
            keep_photo(key)
    return row


def _import_rows(actor, space, value, images):
    """Caller's transaction, space locked: the image rows and the checked template."""
    mapping = {ref: _prepare_asset(actor, space, image) for ref, image in images.items()}
    try:
        document = _map_ids(value["document"], mapping)
    except (KeyError, TypeError, AttributeError):
        raise ValidationError({"file": gettext("The design refers to an image the file does not carry.")}) from None
    clean = designs.validated(space.pk, document, check_contrast=False)
    if clean.get("source"):
        raise ValidationError({"file": gettext("Badge-designer designs are imported through the badge designer.")})
    name = value.get("name") if isinstance(value.get("name"), str) else ""
    description = value.get("description") if isinstance(value.get("description"), str) else ""
    hint = value.get("domain_hint") if value.get("domain_hint") in ("", "member_cards", "id_programme", "event_card",
                                                                   "event_ticket", "staff_cards") else ""
    return _save(actor, space, name, description, clean, hint, None, "card_template.imported")
