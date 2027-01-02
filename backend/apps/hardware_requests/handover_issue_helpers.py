from collections import Counter, defaultdict

from django.utils.translation import gettext

from apps.audit import services as audit
from apps.boxes.access import inventory_qr_codes
from apps.boxes.models import QrCode, QrScanEvent
from apps.boxes.qr_lookup import by_scanned_key, normalize_scanned, scanned_in_q
from apps.hardware_requests.models import HardwareRequestItemAsset
from apps.hardware_requests.workflow_errors import InvalidTransition, RequestValidationError
from apps.inventory import availability
from apps.inventory.models import InventoryAsset, TrackingMode


def _scan_required():
    return RequestValidationError(
        gettext("Individual-tracked products require scanned asset QR codes for handout."), replay_code="qr_mismatch",
    )


def validate_broken_rejects(locked, rejects_by_item):
    """Counted rejects cannot replace a tracked unit's QR."""
    items = {item.id: item for item in locked.items.select_related("product")}
    for item_id, (broken, _disposition) in rejects_by_item.items():
        item = items.get(item_id)
        if item is None:
            raise RequestValidationError(gettext("Unknown item in broken rejects."))
        if broken > item.accepted_quantity:
            raise RequestValidationError(
                gettext("Cannot reject more units as broken than were accepted.")
            )
        if item.product.tracking_mode == TrackingMode.INDIVIDUAL:
            raise RequestValidationError(
                gettext("Scan the specific unit QR to reject an individually tracked item at handover.")
            )


def _resolve_scans(request, payloads, *, lock):
    if not payloads:
        return []
    qrs = inventory_qr_codes(QrCode.objects.all()).filter(
        scanned_in_q(payloads), makerspace_id=request.makerspace_id,
    ).order_by("pk")
    if lock:
        qrs = qrs.select_for_update()
    qrs_by_payload = by_scanned_key(qrs)
    scans = []
    seen = set()
    for payload in payloads:
        qr = qrs_by_payload.get(normalize_scanned(payload))
        if qr is None or qr.target_type != QrCode.TargetType.ASSET:
            raise _scan_required()
        if qr.status != QrCode.Status.ACTIVE:
            raise RequestValidationError(gettext("QR code is not active for this makerspace."), replay_code="qr_revoked")
        if qr.target_id in seen:
            raise InvalidTransition(gettext("The same QR code was scanned more than once."), replay_code="qr_mismatch")
        seen.add(qr.target_id)
        scans.append(qr)

    assets = InventoryAsset.objects.filter(
        pk__in=seen, makerspace_id=request.makerspace_id, status=InventoryAsset.Status.AVAILABLE,
    ).order_by("pk")
    if lock:
        assets = assets.select_for_update()
    assets_by_id = {asset.pk: asset for asset in assets}
    if len(assets_by_id) != len(scans):
        raise _scan_required()
    return [(qr, assets_by_id[qr.target_id]) for qr in scans]


def prepare_issue(request, rejects, issue_quantities, asset_qr_payloads=None):
    """Resolve rejects and allocate the scans. A preview omits issued asset scans."""
    items = list(request.items.select_related("product").order_by("product_id", "pk"))
    individual = defaultdict(list)
    for item in items:
        if item.product.tracking_mode == TrackingMode.INDIVIDUAL and item.accepted_quantity:
            individual[item.product_id].append(item)

    counted = {}
    unit_rejects = []
    summary = []
    for entry in rejects:
        if entry.get("asset_qr_payload"):
            unit_rejects.append(entry)
            continue
        quantity = int(entry.get("broken", 0))
        if quantity <= 0:
            continue  # pinned (0120/1.0.0): a counted entry with no positive broken count is ignored, not validated
        item_id = entry.get("item_id")
        if item_id is None:
            raise RequestValidationError(gettext("A counted reject needs a request line."))
        item_id = int(item_id)
        if item_id in counted:
            raise RequestValidationError(gettext("Use one counted reject per request line."))
        disposition = entry.get("disposition", availability.REJECT_NEEDS_FIX)
        if disposition not in {availability.REJECT_NEEDS_FIX, availability.REJECT_REMOVE}:
            raise RequestValidationError(gettext("Provide a nonnegative reject quantity and a counted disposition."))
        counted[item_id] = (quantity, disposition)
        summary.append({"item_id": item_id, "quantity": quantity, "disposition": disposition})
    if counted:
        validate_broken_rejects(request, counted)

    rejecting = [entry["asset_qr_payload"] for entry in unit_rejects]
    scans = _resolve_scans(request, rejecting + list(asset_qr_payloads or []), lock=asset_qr_payloads is not None)
    rejections = defaultdict(Counter)
    for entry in summary:
        rejections[entry["item_id"]][entry["disposition"]] = entry["quantity"]

    rejected_assets = []
    for entry, (qr, asset) in zip(unit_rejects, scans):
        item = next((
            item for item in individual[asset.product_id]
            if (not entry.get("item_id") or entry["item_id"] == item.pk)
            and sum(rejections[item.pk].values()) < item.accepted_quantity
        ), None)
        if item is None:
            raise RequestValidationError(gettext("The rejected asset is not on an accepted line of this request."))
        disposition = entry.get("disposition", availability.REJECT_NEEDS_FIX)
        if disposition not in {availability.REJECT_NEEDS_FIX, availability.REJECT_DAMAGED}:
            raise RequestValidationError(gettext("Reject the scanned unit to maintenance or damaged stock."))
        rejections[item.pk][disposition] += 1
        status = (InventoryAsset.Status.MAINTENANCE if disposition == availability.REJECT_NEEDS_FIX
                  else InventoryAsset.Status.DAMAGED)
        rejected_assets.append((item, qr, asset, status))
        summary.append({"item_id": item.pk, "asset_id": asset.pk, "qr_id": qr.pk,
                        "quantity": 1, "disposition": disposition})

    lines = availability.request_issue_lines(items, rejections, issue_quantities)
    issued_assets = []
    if asset_qr_payloads is not None:
        by_product = defaultdict(list)
        for qr, asset in scans[len(rejecting):]:
            by_product[asset.product_id].append((qr, asset))
        issued_by_item = {line["item_id"]: line["issued"] for line in lines}
        for item_group in individual.values():
            for item in item_group:
                product_scans = by_product[item.product_id]
                count = issued_by_item[item.pk]
                if len(product_scans) < count:
                    raise _scan_required()
                issued_assets.extend(
                    (item, qr, asset, InventoryAsset.Status.ISSUED) for qr, asset in product_scans[:count]
                )
                del product_scans[:count]
        if any(by_product.values()):
            raise _scan_required()
    return lines, rejections, summary, rejected_assets + issued_assets


def record_issue_assets(actor, request, assets):
    for item, qr, asset, status in assets:
        QrScanEvent.objects.create(
            makerspace=request.makerspace, qr_code=qr, request=request, actor=actor,
            context=QrScanEvent.Context.ISSUE,
        )
        if status == InventoryAsset.Status.ISSUED:
            HardwareRequestItemAsset.objects.create(
                request_item=item, asset=asset, outcome=HardwareRequestItemAsset.Outcome.ISSUED,
            )
            audit.record(
                actor, "asset.issued", makerspace=request.makerspace, target=asset,
                meta={"request_id": request.pk, "request_item_id": item.pk, "qr_id": qr.pk},
            )
