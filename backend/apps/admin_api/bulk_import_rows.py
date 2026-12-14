from collections import defaultdict

from django.utils.translation import gettext

from apps.boxes.external_qr import value_error
from apps.boxes.models import Box
from apps.boxes.qr_lookup import normalize_scanned
from apps.inventory.availability_types import MAX_STOCK_QUANTITY
from apps.inventory.models import Category, InventoryProduct, PublicAvailabilityMode, TrackingMode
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


def _normalize_row(makerspace, row, mapping):
    data = {}
    errors = {}
    warnings = {}
    for field in VALID_FIELDS:
        column = mapping.get(field)
        if column:
            data[field] = row.get(column)
    for field in REQUIRED_FIELDS:
        if data.get(field) in (None, ""):
            errors[field] = "This field is required."
    if "name" in data and data["name"] is not None and not isinstance(data["name"], str):
        errors["name"] = gettext("Must be a string.")
        # Invalid rows still appear in the preview. Keep their normalized name
        # safe for the QR conflict pass, which indexes names in sets and dicts.
        data["name"] = ""
    for field in DETAIL_WARNING_FIELDS:
        column = mapping.get(field)
        if column and data.get(field) in (None, ""):
            warnings[field] = "Optional detail is blank."

    for field in QUANTITY_BUCKET_FIELDS:
        if field in data:
            data[field] = _int_value(data[field], field, errors)
    for field in ["is_public", "public_self_checkout_enabled", "show_public_count"]:
        if field in data:
            data[field] = _bool_value(data[field])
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
    if box_code:
        box = Box.objects.filter(makerspace=makerspace, code=box_code).first()
        if box is None:
            errors["box_code"] = "Box code does not exist in this makerspace."
        else:
            data["box_id"] = box.id
    image_key = str(data.get("image_key") or "").strip()
    if image_key and not image_key.startswith(f"items/{makerspace.id}/"):
        errors["image_key"] = "Image key must belong to this makerspace."
    data["image_key"] = image_key

    if "qr_code" in data:
        data["qr_code"] = normalize_scanned(data["qr_code"])
        if data["qr_code"] and value_error(data["qr_code"]):
            errors["qr_code"] = value_error(data["qr_code"])

    category_name = str(data.pop("category", "") or "").strip()
    if category_name:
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


def _bool_value(value):
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


def _existing_names(makerspace, rows, mapping):
    name_column = mapping.get("name")
    if not name_column:
        return {}
    names = {row[name_column] for row in rows if isinstance(row.get(name_column), str) and row[name_column]}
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
