import hashlib
import json

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspace_rows
from apps.accounts import rbac
from apps.admin_api.permissions import require_action
from apps.audit import services as audit
from apps.boxes.access import require_labelable_asset
from apps.boxes.exceptions import Conflict
from apps.boxes.models import Box, QrCode
from apps.boxes.serializers import QrCodeSerializer
from apps.inventory import availability
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused
from apps.makerspaces import limits
from apps.makerspaces.guards import require_module, require_module_locked
from apps.makerspaces.models import Makerspace
from apps.operations.models import AssetGenerationReceipt, QrPrintBatch, QrPrintBatchItem
from .exceptions import OperationsInvalidTransition


def _bounded_text(value, model, field):
    try:
        return serializers.CharField(
            max_length=model._meta.get_field(field).max_length, trim_whitespace=False,
        ).run_validation(value)
    except ValidationError as exc:
        raise ValidationError({field: exc.detail}) from exc


def _target_label(qr, label_text):
    if qr.target_type == QrCode.TargetType.BOX:
        return label_text or Box.objects.get(pk=qr.target_id).label
    if qr.target_type == QrCode.TargetType.ASSET:
        asset = get_object_or_404(
            InventoryAsset.objects.select_for_update(of=("self",)).select_related("product"),
            pk=qr.target_id, makerspace_id=qr.makerspace_id,
        )
        require_labelable_asset(asset)
        if label_text:
            return label_text
        return f"{asset.product.name} - {asset.asset_tag}"
    return label_text or InventoryProduct.objects.get(pk=qr.target_id).name


@transaction.atomic
def add_qr_to_batch(batch, qr, label_text="", sort_order=None):
    # The asset check and the print-item FK must both see the same QR binding.
    qr = get_object_or_404(QrCode.objects.select_for_update(no_key=True), pk=qr.pk)
    # Serialize additions and relabels against the first send/print transition.
    batch = QrPrintBatch.objects.select_for_update().get(pk=batch.pk)
    if batch.status != QrPrintBatch.Status.DRAFT:
        raise OperationsInvalidTransition(gettext("Only draft QR print batches can be modified."))
    if qr.makerspace_id != batch.makerspace_id:
        raise ValidationError(gettext("QR code belongs to a different makerspace."))
    # A retired unit's code is revoked as well: the label check comes first, so staff read the real reason.
    resolved_label = _bounded_text(_target_label(qr, label_text), QrPrintBatchItem, "label_text")
    if qr.status != QrCode.Status.ACTIVE:  # the printed ZIP keeps active codes only
        raise ValidationError(gettext("This QR code is revoked."))
    explicit_sort_order = sort_order is not None
    if sort_order is None:
        sort_order = batch.items.count()
    # A new label takes the place of a revoked one for the same thing: a revoked code is never printed again.
    revoked = list(batch.items.filter(target_type=qr.target_type, target_id=qr.target_id,
                                      qr_code__status=QrCode.Status.REVOKED))
    if revoked and not batch.items.filter(qr_code=qr).exists():
        kept = revoked.pop(0)
        kept.qr_code = qr
        kept.save(update_fields=["qr_code"])
    batch.items.filter(pk__in=[item.pk for item in revoked]).delete()
    item, created = QrPrintBatchItem.objects.get_or_create(
        batch=batch,
        qr_code=qr,
        defaults={
            "label_text": resolved_label,
            "target_type": qr.target_type,
            "target_id": qr.target_id,
            "sort_order": sort_order,
        },
    )
    if not created:
        update_fields = ["label_text", "target_type", "target_id"]
        item.label_text = resolved_label
        item.target_type = qr.target_type
        item.target_id = qr.target_id
        if explicit_sort_order:
            item.sort_order = sort_order
            update_fields.append("sort_order")
        item.save(update_fields=update_fields)
    return item


def _create_asset_qr(actor, asset):
    qr, _ = QrCode.objects.get_or_create(
        makerspace=asset.makerspace,
        target_type=QrCode.TargetType.ASSET,
        target_id=asset.id,
        status=QrCode.Status.ACTIVE,
        defaults={"created_by": actor},
    )
    return qr


def _assets_missing_active_qr(product, limit):
    assets = product.assets.filter(makerspace_id=product.makerspace_id).exclude(status=InventoryAsset.Status.RETIRED)
    asset_ids_with_qr = QrCode.objects.filter(
        makerspace=product.makerspace,
        target_type=QrCode.TargetType.ASSET,
        target_id__in=assets.values("id"),
        status=QrCode.Status.ACTIVE,
    ).values("target_id")
    return list(
        assets.select_for_update()
        .exclude(id__in=asset_ids_with_qr)
        .order_by("created_at", "id")[:limit]
    )


def generate_assets_with_qr(actor, product, data):
    created = []
    with transaction.atomic():
        # Quota checks also lock the tenant. Take that lock before product/batch
        # so generation and first-send cannot acquire these rows in reverse order.
        spaces = rbac.scope_by_action(actor, rbac.Action.MANAGE_QR, Makerspace.objects.all(), field="id")
        space = get_object_or_404(lock_makerspace_rows((product.makerspace_id,), role="write", rows=spaces, no_key=True))
        require_module(space, "asset_units")
        wants_batch = bool(data.get("print_batch_id") or data.get("create_print_batch"))
        if wants_batch:
            space = require_module_locked(space, "qr_print_batches")
        batch = None
        if data.get("print_batch_id"):
            batches = rbac.scope_by_action(actor, rbac.Action.MANAGE_QR, QrPrintBatch.objects.all())
            batch = get_object_or_404(batches.select_for_update(), pk=data["print_batch_id"], makerspace=space)
        missing_qr_assets = [] if data.get("add_units") else _assets_missing_active_qr(product, data["count"])
        product = InventoryProduct.objects.select_for_update().get(pk=product.pk, makerspace=space)
        product.makerspace = space
        if batch is None and data.get("create_print_batch"):
            title = _bounded_text(f"{product.name} unit QR labels", QrPrintBatch, "title")
        serials = data.get("serial_numbers") or []
        name_prefix = data.get("name_prefix") or product.name
        existing_count = product.assets.count()
        remaining_count = data["count"] - len(missing_qr_assets)
        used_tags = set(InventoryAsset.objects.filter(
            makerspace=space, asset_tag__startswith=f"{product.pk}-",
        ).values_list("asset_tag", flat=True)) if remaining_count else set()
        new_units = []
        number = existing_count
        while len(new_units) < remaining_count:
            number += 1
            tag = f"{product.pk}-{number:04d}"
            if tag not in used_tags:
                new_units.append((number, tag))
        if wants_batch:
            # Validate the composed labels before any product/unit/QR/batch write.
            captions = [f"{name_prefix} {asset.asset_tag}" for asset in missing_qr_assets]
            captions += [f"{name_prefix} {number}" for number, _ in new_units]
            for caption in captions:
                _bounded_text(caption, QrPrintBatchItem, "label_text")
        if product.tracking_mode != TrackingMode.INDIVIDUAL:
            # Decision 1091: a unit QR never flips the mode. The flip used to rebuild every bucket from
            # the new units alone, erasing issued/reserved stock of a quantity item.
            raise TrackingConversionRefused(
                "convert_first",
                gettext("This item is quantity-tracked. Convert it to individual tracking first; "
                        "that creates its units safely."),
            )
        if batch is None and data.get("create_print_batch"):
            batch = QrPrintBatch.objects.create(makerspace=space, title=title, created_by=actor)

        for asset in missing_qr_assets:
            qr = _create_asset_qr(actor, asset)
            if batch:
                add_qr_to_batch(batch, qr, label_text=f"{name_prefix} {asset.asset_tag}")
            created.append({"asset": asset, "qr": qr})

        limits.check_quota(product.makerspace, "assets", adding=remaining_count)
        for idx, (next_number, asset_tag) in enumerate(new_units):
            asset = InventoryAsset.objects.create(
                makerspace=product.makerspace,
                product=product,
                box=product.box,
                asset_tag=asset_tag,
                serial_number=serials[idx] if idx < len(serials) else "",
                notes=f"{name_prefix} #{next_number}",
            )
            qr = _create_asset_qr(actor, asset)
            if batch:
                add_qr_to_batch(batch, qr, label_text=f"{name_prefix} {next_number}")
            created.append({"asset": asset, "qr": qr})

        availability.reconcile_individual_product_from_assets(product)
        audit.record(actor, "asset_units.generated", makerspace=product.makerspace, target=product, meta={"count": data["count"]})
    return created, batch


@transaction.atomic
def generate_assets_response(actor, product, data, key):
    if key is None and data["add_units"]:
        raise ValidationError({"detail": gettext("Supply an Idempotency-Key to add units.")},
                              code="idempotency_key_required")
    if key is not None and (not 1 <= len(key) <= 128 or any(not 33 <= ord(char) <= 126 for char in key)):
        raise ValidationError(
            {"detail": gettext("Idempotency-Key must contain 1 to 128 visible ASCII characters.")},
            code="invalid_idempotency_key",
        )
    space = require_module_locked(product.makerspace_id, "asset_units")
    require_action(actor, rbac.Action.MANAGE_QR, space.pk)
    if data.get("print_batch_id") or data.get("create_print_batch"):
        require_module(space, "qr_print_batches")
    if key is not None:
        key_hash = hashlib.sha256(f"{actor.pk}:{key}".encode()).hexdigest()
        payload = json.dumps({"product": product.pk, "data": data}, sort_keys=True)
        request_hash = hashlib.sha256(payload.encode()).hexdigest()
        receipt = AssetGenerationReceipt.objects.filter(makerspace=space, key_fingerprint=key_hash).first()
        if receipt is not None:
            if receipt.request_fingerprint != request_hash:
                raise Conflict(gettext("This Idempotency-Key was already used with a different payload."),
                               code="idempotency_key_reused")
            return _replay_asset_generation(space, receipt.result)

    created, batch = generate_assets_with_qr(actor, product, data)
    result = {"assets": [
        {"id": pair["asset"].pk, "asset_tag": pair["asset"].asset_tag, "qr": QrCodeSerializer(pair["qr"]).data}
        for pair in created
    ], "print_batch_id": batch.pk if batch else None}
    if key is not None:
        # Keep the exact result without duplicating printable QR payloads in the receipt.
        snapshot = {"assets": [
            {**row, "qr": {name: value for name, value in row["qr"].items() if name != "payload"}}
            for row in result["assets"]
        ], "print_batch_id": result["print_batch_id"]}
        AssetGenerationReceipt.objects.create(
            makerspace=space, key_fingerprint=key_hash, request_fingerprint=request_hash, result=snapshot,
        )
    return result


def _replay_asset_generation(space, snapshot):
    ids = [row["qr"]["id"] for row in snapshot["assets"]]
    payloads = dict(QrCode.objects.filter(makerspace=space, pk__in=ids).values_list("pk", "payload"))
    if len(payloads) != len(ids):
        raise Conflict(gettext("The generated QR labels are no longer in this makerspace."),
                       code="idempotency_result_unavailable")
    return {**snapshot, "assets": [
        {**row, "qr": {**row["qr"], "payload": payloads[row["qr"]["id"]]}} for row in snapshot["assets"]
    ]}


def mark_batch_printed(actor, batch):
    with transaction.atomic():
        space = require_module_locked(batch.makerspace_id, "qr_print_batches")
        locked = QrPrintBatch.objects.select_for_update().get(pk=batch.pk, makerspace=space)
        # Only a draft batch can be marked printed: block re-printing and prevent an
        # archived batch from being silently unarchived back to printed.
        if locked.status != QrPrintBatch.Status.DRAFT:
            raise OperationsInvalidTransition(
                gettext('Only draft QR print batches can be marked printed (status: {status}).').format(status=locked.status)
            )
        locked.status = QrPrintBatch.Status.PRINTED
        locked.printed_at = timezone.now()
        locked.save(update_fields=["status", "printed_at"])
        audit.record(actor, "qr_print_batch.printed", makerspace=locked.makerspace, target=locked)
        return locked

