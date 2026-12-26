from django.db import IntegrityError, transaction
from django.utils.translation import gettext
from django.utils.text import slugify
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspace
from apps.admin_api import bulk_import_qr
from apps.admin_api.bulk_import_preview import preview_import
from apps.admin_api.bulk_import_rows import QUANTITY_BUCKET_FIELDS, _probe_image, initial_stock_problem
from apps.inventory import public_image_storage
from apps.audit import services as audit
from apps.boxes.external_qr import assign_external_qr
from apps.boxes.models import Box, QrCode
from apps.inventory.models import Category, InventoryProduct, TrackingMode
from apps.inventory.public_image_storage import release_public_image_on_commit
from apps.inventory.tracking_conversion import add_units
from apps.makerspaces import limits
from apps.managed_hosting.extra_quotas import ExtraQuotaReached
from apps.operations.cloud_jobs import bounded


class ImportRowRefused(Exception):
    def __init__(self, code, errors):
        self.code = code
        self.errors = errors


def apply_import(actor, makerspace, rows, mapping, progress_callback=None, allow_partial=False, *, name_counts=None):
    preview = preview_import(makerspace, rows, mapping, progress_callback, actor=actor, name_counts=name_counts)
    # QR conflicts are never skipped: a label must not be half-imported or guessed.
    blocking = any(entry.get("code") != "ambiguous_item_name" for entry in preview["errors"])
    if (blocking and not allow_partial) or bulk_import_qr.has_blocking_errors(preview):
        return {**preview, "applied": False}
    created = 0
    updated = 0
    # The columns the sheet really carries (the preview resolved the default mapping when none was sent).
    resolved_mapping = mapping or preview.get("mapping") or {}
    mapped = {field for field, column in resolved_mapping.items() if column}
    mode_mapped = "tracking_mode" in mapped
    # Storage is asked before the space lock; only quota and rows are decided under it.
    probes = {
        key: _probe_image(key)
        for key in {item["data"].get("image_key") for item in preview["rows"] if item["action"] != "error"}
        if key
    }
    with transaction.atomic():
        # Serialize imports even when the space has no product limit.
        makerspace = lock_makerspace(makerspace.pk, role="write", no_key=True)
        import_names = {
            item["data"]["name"]
            for item in preview["rows"]
            if item["action"] != "error"
        }
        existing_names = set(
            InventoryProduct.objects.filter(
                makerspace=makerspace,
                name__in=import_names,
            ).values_list("name", flat=True)
        )
        limits.check_quota(
            makerspace,
            "products",
            adding=len(import_names - existing_names),
        )
        for item in preview["rows"]:
            bounded.check()
            if item["action"] == "error":
                continue
            try:
                with transaction.atomic():
                    was_created = _apply_import_row(actor, makerspace, item, mode_mapped, mapped, probes)
            except ImportRowRefused as exc:
                item["action"] = "error"
                preview["errors"].append({"row": item["row"], "code": exc.code, "errors": exc.errors})
                preview["valid"] = False
                continue
            except IntegrityError as exc:
                _record_row_integrity_error(preview, item, exc)
                continue
            if was_created:
                created += 1
            else:
                updated += 1
        audit.record(
            actor,
            "inventory.bulk_imported",
            makerspace=makerspace,
            target=makerspace,
            meta={"created": created, "updated": updated},
        )
    _refresh_summary(preview)
    return {
        **preview,
        "applied": True,
        "partial": bool(preview["errors"]),
        "created": created,
        "updated": updated,
    }


# Optional columns whose normalised value has a default: on UPDATE an absent column must leave the field alone
# (decision 1139); only a column that is present, even with an empty cell, may write it.
_DEFAULTED_ON_ABSENT = {
    "box": "box_code", "is_public": "is_public", "public_self_checkout_enabled": "public_self_checkout_enabled",
    "show_public_count": "show_public_count", "public_availability_mode": "public_availability_mode",
    "image_key": "image_key",
}


def _apply_import_row(actor, makerspace, item, mode_mapped=False, mapped=None, probes=None):
    data = dict(item["data"])
    box_id = data.pop("box_id", None)
    qr_code = data.pop("qr_code", "")
    box = Box.objects.filter(makerspace=makerspace, pk=box_id).first() if box_id else None
    name = data.pop("name")
    category_name = data.pop("category_name", "")
    if category_name:
        category, was_category_created = _category_for_name(makerspace, category_name)
        data["category_id"] = category.id
        if was_category_created:
            audit.record(
                actor,
                "category.created",
                makerspace=makerspace,
                target=category,
                meta={"source": "bulk_import"},
            )
    products = InventoryProduct.objects.select_for_update().filter(makerspace=makerspace, name=name)
    try:
        product = products.get()
    except InventoryProduct.MultipleObjectsReturned as exc:
        raise ImportRowRefused("ambiguous_item_name", {
            "name": gettext("Multiple items have this name. Rename one before importing this row."),
        }) from exc
    except InventoryProduct.DoesNotExist:
        code, errors = initial_stock_problem(makerspace, data)
        if errors:
            raise ImportRowRefused(code, errors)
        _account_for_image(makerspace, data.get("image_key"), probes=probes)
        product = InventoryProduct.objects.create(makerspace=makerspace, name=name, box=box, **data)
        if product.tracking_mode == TrackingMode.INDIVIDUAL:
            add_units(product, product.total_quantity)
        _link_qr(actor, makerspace, product, qr_code)
        return True
    mode = data.pop("tracking_mode", product.tracking_mode)  # never written on update (decision 1091)
    if mode_mapped and mode != product.tracking_mode:
        raise IntegrityError("Tracking mode of an existing item changes only through the convert-tracking action.")
    update_defaults = {
        field: value for field, value in data.items() if field not in QUANTITY_BUCKET_FIELDS
    }
    update_defaults["box"] = box
    if mapped is not None:
        for field, column in _DEFAULTED_ON_ABSENT.items():
            if column not in mapped:
                update_defaults.pop(field, None)
    if "image_key" in update_defaults:
        _account_for_image(makerspace, update_defaults["image_key"], product=product, probes=probes)
    for field, value in update_defaults.items():
        setattr(product, field, value)
    product.save(update_fields=[*update_defaults.keys(), "updated_at"])
    _link_qr(actor, makerspace, product, qr_code)
    return False


def _account_for_image(makerspace, key, *, product=None, probes=None):
    old_key = product.image_key if product else ""
    if key == old_key:
        return
    if key:
        product_id = product.pk if product else None
        if public_image_storage.public_image_key_in_use(makerspace.pk, key, product_id=product_id):
            size, error = None, gettext("This image is already in use.")
        else:
            size, error = probes[key] if probes and key in probes else (None, gettext("The image changed. Retry the import."))
        if error:
            raise ImportRowRefused("invalid_row", {"image_key": error})
        try:
            limits.charge_upload(makerspace, size, object_key=key)
        except (ValidationError, ExtraQuotaReached) as exc:
            detail = exc.detail if isinstance(exc.detail, dict) else {}
            code = str(detail.get("code", "limit_reached"))
            raise ImportRowRefused(code, {"image_key": str(detail.get("detail", exc))}) from exc
    if old_key:
        # An invalid legacy key must not delete an object that still has another holder.
        from apps.inventory.public_image_storage import public_image_key_in_use
        from apps.admin_api.bulk_import_rows import _image_key_error

        if not _image_key_error(makerspace, old_key) and not public_image_key_in_use(
            makerspace.pk, old_key, product_id=product.pk,
        ):
            release_public_image_on_commit(makerspace, old_key)


def _link_qr(actor, makerspace, product, qr_code):
    # An ExternalQrConflict here (a race since preview) is not an IntegrityError, so it
    # escapes the row savepoint and rolls the WHOLE import back.
    if qr_code:
        assign_external_qr(actor, makerspace, qr_code, QrCode.TargetType.PRODUCT, product, source="bulk_import")


def _record_row_integrity_error(preview, item, exc):
    item["action"] = "error"
    message = _short_db_message(exc)
    preview["errors"].append({"row": item["row"], "errors": {"__all__": message}})
    preview["valid"] = False


def _short_db_message(exc):
    message = str(exc).strip()
    if not message:
        return "Database integrity error."
    return message.splitlines()[0][:240]


def _refresh_summary(preview):
    rows = preview["rows"]
    preview["summary"] = {
        **preview["summary"],
        "create": sum(1 for item in rows if item["action"] == "create"),
        "update": sum(1 for item in rows if item["action"] == "update"),
        "errors": len(preview["errors"]),
        "warnings": len(preview["warnings"]),
        "total": len(rows),
    }


def _category_for_name(makerspace, name):
    base_slug = slugify(name) or "category"
    slug = base_slug
    for _attempt in range(2):
        category = Category.objects.filter(makerspace=makerspace, name__iexact=name).first()
        if category:
            return category, False
        slug = base_slug
        suffix = 2
        while Category.objects.filter(makerspace=makerspace, slug=slug).exists():
            slug = f"{base_slug}-{suffix}"
            suffix += 1
        try:
            with transaction.atomic():
                return Category.objects.create(makerspace=makerspace, name=name, slug=slug), True
        except IntegrityError:
            continue
    category = Category.objects.filter(makerspace=makerspace, name__iexact=name).first()
    if category:
        return category, False
    with transaction.atomic():
        return Category.objects.create(makerspace=makerspace, name=name, slug=slug), True
