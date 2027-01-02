from collections import defaultdict
import re
from pathlib import PurePosixPath

from django.conf import settings

from django.utils.translation import gettext

from apps.boxes.external_qr import value_error
from apps.boxes.models import Box
from apps.boxes.qr_lookup import normalize_scanned
from apps.inventory.availability_types import MAX_STOCK_QUANTITY
from apps.inventory.models import Category, InventoryProduct, PublicAvailabilityMode, TrackingMode
from apps.inventory import public_image_storage
from apps.makerspaces.platform import module_enabled


REQUIRED_FIELDS = {"name", "total_quantity", "available_quantity"}
OPTIONAL_FIELDS = {
    "description",
    "image_key",
    "tracking_mode",
    "is_public",
    "public_self_checkout_enabled",
    "show_public_count",
    "public_availability_mode",
    "storage_location",
    "category",
    "box_code",
    "reserved_quantity",
    "issued_quantity",
    "damaged_quantity",
    "lost_quantity",
    "needs_fix_quantity",
    # A label printed outside SpaceWorks, linked on apply (`bulk_import_qr`).
    "qr_code",
}
VALID_FIELDS = REQUIRED_FIELDS | OPTIONAL_FIELDS
QUANTITY_BUCKET_FIELDS = {
    "total_quantity",
    "available_quantity",
    "reserved_quantity",
    "issued_quantity",
    "damaged_quantity",
    "lost_quantity",
    "needs_fix_quantity",
}
DETAIL_WARNING_FIELDS = {"description", "storage_location", "category", "image_key"}


def _default_mapping(rows):
    if not rows:
        return {}
    lower = {str(key).strip().lower(): key for key in rows[0].keys()}
    return {field: lower[field] for field in VALID_FIELDS if field in lower}


def _image_key_error(makerspace, key):
    if not key:
        return None
    extensions = {extension for values in settings.PUBLIC_IMAGE_ALLOWED_MIME.values() for extension in values}
    if (not public_image_storage.is_safe_object_key(key)
            or not re.fullmatch(rf"items/{makerspace.pk}/[0-9a-f]{{32}}\.[a-z0-9]+", key)
            or PurePosixPath(key).suffix not in extensions):
        return gettext("Use a valid inventory image key from this makerspace.")
    return None


def _image_size(makerspace, key, *, product_id=None):
    if public_image_storage.public_image_key_in_use(makerspace.pk, key, product_id=product_id):
        return None, gettext("This image is already in use.")
    return _probe_image(key)


def _probe_image(key):
    """The storage half of `_image_size`: run it before any lock."""
    try:
        size = public_image_storage.object_size(key)
        if size is not None and 0 < size <= settings.PUBLIC_IMAGE_MAX_BYTES:
            if not public_image_storage.sniff_is_valid_image(key):
                return None, gettext("Uploaded file is not a valid image.")
    except public_image_storage.StorageUnavailable:
        return None, gettext("Image storage is temporarily unavailable.")
    if size is None or not 0 < size <= settings.PUBLIC_IMAGE_MAX_BYTES:
        return None, gettext("The image is missing or exceeds the allowed size.")
    return size, None


def _normalize_row(makerspace, row, mapping):
    data = {}
    errors = {}
    warnings = {}
    for field in VALID_FIELDS:
        column = mapping.get(field)
        if column:
            data[field] = row.get(column)
    for field, value in data.items():
        if isinstance(value, str):
            data[field] = value.strip()
    for field in REQUIRED_FIELDS:
        if data.get(field) in (None, ""):
            errors[field] = "This field is required."
    if "name" in data and data["name"] is not None and not isinstance(data["name"], str):
        errors["name"] = gettext("Must be a string.")
        # Invalid rows still appear in the preview. Keep their normalized name
        # safe for the QR conflict pass, which indexes names in sets and dicts.
        data["name"] = ""
    max_lengths = {field: InventoryProduct._meta.get_field(field).max_length
                   for field in ("name", "storage_location", "image_key")}
    max_lengths.update(description=10000, category=Category._meta.get_field("name").max_length,
                       box_code=Box._meta.get_field("code").max_length)
    for field, limit in max_lengths.items():
        if field in data and data[field] is not None:
            data[field] = str(data[field]).strip()
            if len(data[field]) > limit:
                errors[field] = gettext("Use at most {limit} characters.").format(limit=limit)
    for field in DETAIL_WARNING_FIELDS:
        column = mapping.get(field)
        if column and data.get(field) in (None, ""):
            warnings[field] = "Optional detail is blank."

    for field in QUANTITY_BUCKET_FIELDS:
        if field in data:
            data[field] = _int_value(data[field], field, errors)
    for field in ["is_public", "public_self_checkout_enabled", "show_public_count"]:
        if field in data:
            parsed = _bool_value(data[field])
            if parsed is None:
                # An unknown word keeps the default rather than silently meaning "no".
                warnings[field] = gettext("Use yes or no (ja/nein, true/false, 1/0). The default was kept.")
                del data[field]
            else:
                data[field] = parsed
    data.setdefault("is_public", True)
    data.setdefault("public_self_checkout_enabled", False)
    data.setdefault("show_public_count", False)
    data.setdefault("tracking_mode", TrackingMode.QUANTITY)
    data.setdefault("public_availability_mode", PublicAvailabilityMode.STATUS_ONLY)
    if data["tracking_mode"] not in TrackingMode.values:
        errors["tracking_mode"] = "Invalid tracking mode."
    if data["public_availability_mode"] not in PublicAvailabilityMode.values:
        errors["public_availability_mode"] = "Invalid public availability mode."

    box_code = data.pop("box_code", None)
    data["box_id"] = None
    if box_code and "box_code" not in errors:
        box = Box.objects.filter(makerspace=makerspace, code=box_code).first()
        if box is None:
            errors["box_code"] = "Box code does not exist in this makerspace."
        else:
            data["box_id"] = box.id
    image_key = str(data.get("image_key") or "").strip()
    if "image_key" not in errors and (error := _image_key_error(makerspace, image_key)):
        errors["image_key"] = error
    data["image_key"] = image_key

    if "qr_code" in data:
        data["qr_code"] = normalize_scanned(data["qr_code"])
        if data["qr_code"] and value_error(data["qr_code"]):
            errors["qr_code"] = value_error(data["qr_code"])

    category_name = str(data.pop("category", "") or "").strip()
    if category_name and "category" not in errors:
        category = Category.objects.filter(makerspace=makerspace, name__iexact=category_name).first()
        data["category_name"] = category_name
        data["category_id"] = category.id if category else None
    return data, errors, warnings


def _int_value(value, field, errors):
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        errors[field] = "Must be an integer."
        return 0
    if isinstance(value, bool) or (not isinstance(value, str) and value != parsed):
        errors[field] = gettext("Must be an integer.")
    elif parsed < 0:
        errors[field] = "Must be non-negative."
    elif parsed > MAX_STOCK_QUANTITY:
        errors[field] = gettext("Quantity is out of range.")
    return parsed


TRUE_WORDS = {"1", "true", "yes", "y", "ja", "x", "wahr"}
FALSE_WORDS = {"0", "false", "no", "n", "nein", "falsch", ""}


def _bool_value(value):
    """True/False for a known word (English or German spreadsheet habits), None for anything else."""
    if isinstance(value, bool):
        return value
    word = "" if value is None else str(value).strip().lower()
    return True if word in TRUE_WORDS else False if word in FALSE_WORDS else None


def _existing_names(makerspace, rows, mapping):
    name_column = mapping.get("name")
    if not name_column:
        return {}
    names = {row[name_column].strip() for row in rows if isinstance(row.get(name_column), str) and row[name_column]}
    matches = defaultdict(list)
    for name, archived in InventoryProduct.objects.filter(
        makerspace=makerspace, name__in=names,
    ).values_list("name", "is_archived"):
        matches[name].append(archived)
    return matches


def _row_action(normalized, existing_names):
    name = normalized.get("name")
    if not name:
        return "error"
    return "update" if name in existing_names else "create"


def initial_stock_problem(makerspace, data):
    protected = QUANTITY_BUCKET_FIELDS - {"total_quantity", "available_quantity"}
    if data.get("available_quantity") != data.get("total_quantity") or any(data.get(field) for field in protected):
        return "invalid_initial_stock", {"total_quantity": gettext("New items must start with all stock available and other buckets empty.")}
    if data.get("tracking_mode") == TrackingMode.INDIVIDUAL and not module_enabled(makerspace, "asset_units"):
        return "module_disabled", {"tracking_mode": gettext("Enable asset units before creating an individually tracked item.")}
    return "", {}
