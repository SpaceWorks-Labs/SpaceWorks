"""Physical units of a direct return, and the replay receipts both kinds of return use."""

from hashlib import sha256
from json import dumps

from django.utils.translation import gettext

from apps.boxes.models import QrCode
from apps.hardware_requests.models import PublicToolLoan, ReturnEvent
from apps.hardware_requests.return_helpers import (
    OUTCOME_MAP, active_asset_qrs, record_asset_return, record_asset_return_scan, remaining_quantity,
)
from apps.hardware_requests.workflow_errors import InvalidTransition, ReturnValidationError
from apps.inventory.models import InventoryAsset


def apply_asset_outcomes(actor, locked, item, resolution, event):
    """Apply the units attributed to this loan and return their IDs for hold release."""
    asset_ids = [int(asset_id) for asset_id in (locked.asset_ids or [])]
    assets = list(
        InventoryAsset.objects.select_for_update()
        .filter(
            pk__in=asset_ids,
            product=item.product,
            makerspace=locked.makerspace,
            status=InventoryAsset.Status.ISSUED,
        )
        .order_by("pk")
    )
    assets_by_id = {asset.pk: asset for asset in assets}
    asset_outcomes = resolution["asset_outcomes"]
    if asset_outcomes:
        requested_ids = [asset["asset_id"] for asset in asset_outcomes]
        if len(set(requested_ids)) != len(requested_ids) or any(
            asset_id not in assets_by_id for asset_id in requested_ids
        ):
            raise ReturnValidationError(gettext("Return asset does not belong to this direct loan."))
        qr_by_asset = active_asset_qrs(locked.request, requested_ids)
        for asset_outcome in asset_outcomes:
            asset = assets_by_id[asset_outcome["asset_id"]]
            asset.status = OUTCOME_MAP[asset_outcome["outcome"]][1]
            asset.save(update_fields=["status", "updated_at"])
            record_asset_return(actor, locked.request, asset, asset_outcome["outcome"], event)
            record_asset_return_scan(actor, locked.request, asset_outcome, qr_by_asset.get(asset.pk))
        return requested_ids

    quantity = resolution["returned"]
    if quantity <= 0:
        return []
    if len(assets) < quantity:
        raise ReturnValidationError(gettext("Return quantity exceeds issued direct loan assets."))
    resolved = assets[:quantity]
    for asset in resolved:
        asset.status = InventoryAsset.Status.AVAILABLE
        asset.save(update_fields=["status", "updated_at"])
        record_asset_return(actor, locked.request, asset, "returned", event)
    return [asset.pk for asset in resolved]


def should_record_return_scan(qr, resolutions, resolved_assets):
    if qr.target_type != QrCode.TargetType.ASSET:
        return True
    if qr.target_id not in resolved_assets:
        raise ReturnValidationError(gettext("Scanned QR does not match this return unit."), replay_code="qr_mismatch")
    for resolution in resolutions:
        for asset in resolution["asset_outcomes"]:
            if asset["asset_id"] == qr.target_id:
                if asset["outcome"] == "missing":
                    return False
                return not (asset.get("qr_payload") and asset.get("capture_source") != "list")
    return True


def release_resolved_holds(loan, resolved_assets):
    loan.asset_ids = [asset_id for asset_id in loan.asset_ids if int(asset_id) not in resolved_assets]
    outstanding_products = {item.product_id for item in loan.request.items.all() if remaining_quantity(item) > 0}
    ids = loan.qr_ids or ([loan.qr_code_id] if loan.qr_code_id else [])
    qrs = QrCode.objects.filter(pk__in=ids, makerspace_id=loan.makerspace_id)
    retained = {
        qr.pk for qr in qrs
        if (
            (qr.target_type == QrCode.TargetType.ASSET and qr.target_id not in resolved_assets)
            or (qr.target_type == QrCode.TargetType.PRODUCT and qr.target_id in outstanding_products)
            or qr.target_type == QrCode.TargetType.BOX
        )
    }
    loan.qr_ids = [qr_id for qr_id in ids if int(qr_id) in retained]
    loan.qr_code_id = next(iter(loan.qr_ids), None)
    loan.save(update_fields=["asset_ids", "qr_ids", "qr_code"])


def return_operation(key, *, notes, qr_payload, capture_source, resolutions, allow_partial, kit_checklist):
    if not key:
        return "", ""
    if len(key) > 128:
        raise ReturnValidationError(gettext("Idempotency-Key must be at most 128 characters."))
    payload = dumps([notes, qr_payload, capture_source, resolutions, allow_partial, kit_checklist],
                    sort_keys=True, separators=(",", ":"))
    return sha256(key.encode()).hexdigest(), sha256(payload.encode()).hexdigest()


def _prior_return(subject, actor, hashed_key):
    request_id = subject.request_id if isinstance(subject, PublicToolLoan) else subject.pk
    return ReturnEvent.objects.filter(
        makerspace_id=subject.makerspace_id, request_id=request_id, actor=actor,
        direct_operation_key=hashed_key,
    ).first()


def return_already_recorded(subject, actor, key):
    """True when this person already recorded a return of this loan under `key`, whatever it contained."""
    return bool(key) and _prior_return(subject, actor, sha256(key.encode()).hexdigest()) is not None


def is_return_replay(subject, actor, operation):
    """True when this person already recorded this return, of a direct loan or a reviewed request. The photo is not
    part of the digest: the same return sent again with a new photo is still the same return (decision 2243)."""
    key, digest = operation
    if not key:
        return False
    prior = _prior_return(subject, actor, key)
    if prior is None:
        return False
    if prior.direct_operation_digest != digest:
        raise InvalidTransition(gettext("This return key was already used for a different return."))
    subject.return_replayed = True  # nothing new is recorded; the kiosk audit row says so
    return True
