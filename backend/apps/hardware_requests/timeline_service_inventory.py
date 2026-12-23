from collections import defaultdict

from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.fields.json import DataContains
from django.db.models.functions import Cast, Coalesce, JSONArray

from apps.boxes.models import QrCode, QrScanEvent
from apps.hardware_requests.display import requester_label
from apps.hardware_requests.models import HardwareRequestItem, HardwareRequestItemAsset, PublicToolLoan
from apps.hardware_requests.timeline_service_requests import (
    DEFAULT_LIMIT,
    _asset_link_event,
    _event,
    _ordered,
    _qr_scan_events,
    _return_events,
)
from apps.inventory.models import InventoryAsset, TrackingMode


def build_inventory_chain_of_custody(product, *, limit=DEFAULT_LIMIT, actor=None):
    items = list(
        HardwareRequestItem.objects.filter(product=product, request__makerspace_id=product.makerspace_id).filter(Q(request__accepted_at__isnull=False) | Q(issued_quantity__gt=0))
        .select_related("request", "request__requester", "request__accepted_by", "request__issued_by", "request__issue_evidence", "request__public_tool_loan", "product")
        .order_by("-request__issued_at", "-request__created_at", "-pk")[:limit]
    )
    requests = {item.request_id: item.request for item in items}
    loans = _product_public_loans(product, requests, limit)
    requests.update({loan.request_id: loan.request for loan in loans})
    request_ids = list(requests)
    events = []
    for item in items:
        events.extend(_loan_item_events(item, actor))
    items_by_id = {item.pk: item for item in items}
    links = HardwareRequestItemAsset.objects.filter(
        request_item_id__in=items_by_id, asset__product_id=product.pk, asset__makerspace_id=product.makerspace_id,
    ).select_related("asset")
    links = links.order_by(Coalesce("returned_at", "issued_at").desc(nulls_last=True), "-pk")[:limit + 1]
    events.extend(_asset_link_event(items_by_id[link.request_item_id], link) for link in links)
    for loan in loans:
        events.extend(_direct_loan_events(loan, actor))
    if request_ids:
        events.extend(_return_events(request_ids, limit=limit + 1, newest=True))
    events.extend(_product_qr_scan_events(product, limit=limit + 1))
    events.extend(_evidence_events_for_requests(requests.values()))
    # Custody asks who has it now: a long history keeps its newest events, still oldest first.
    ordered, truncated = _ordered(events, limit, newest=True)
    return {
        "product_id": product.pk,
        "product_name": product.name,
        "tracking_mode": product.tracking_mode,
        "limit": limit,
        "truncated": truncated,
        "events": ordered,
        "asset_groups": _asset_groups(product, ordered) if product.tracking_mode == TrackingMode.INDIVIDUAL else [],
        "quantity_summary": _quantity_summary(items, loans) if product.tracking_mode == TrackingMode.QUANTITY else None,
    }


def _loan_item_events(item, actor=None):
    request = item.request
    return [
        _event(
            "direct_loan" if hasattr(request, "public_tool_loan") else "request_accepted",
            request.issued_at or request.accepted_at or request.created_at,
            request.issued_by or request.accepted_by,
            item.pk,
            {"request_id": request.pk, "request_item_id": item.pk, "product_id": item.product_id, "product_name": item.product.name, "requester": requester_label(request, viewer=actor), "accepted_quantity": item.accepted_quantity, "issued_quantity": item.issued_quantity, "returned_quantity": item.returned_quantity, "damaged_quantity": item.damaged_quantity, "missing_quantity": item.missing_quantity},
        )
    ]


def _direct_loan_events(loan, actor=None):
    return [
        _event(
            "direct_loan",
            loan.checked_out_at,
            loan.request.issued_by,
            loan.pk,
            {"loan_id": loan.pk, "request_id": loan.request_id, "source": loan.source, "status": loan.status, "target_label": loan.target_label, "requester": requester_label(loan.request, viewer=actor), "returned_at": loan.returned_at},
        )
    ]


def _product_public_loans(product, requests, limit):
    matching_item = HardwareRequestItem.objects.filter(request_id=OuterRef("request_id"), product=product)
    assets = product.assets.filter(makerspace_id=product.makerspace_id)
    matching_asset = assets.filter(
        Q(DataContains(OuterRef("asset_ids"), JSONArray("pk")))
        | Q(DataContains(OuterRef("asset_ids"), JSONArray(Cast("pk", CharField())))),
    )
    return list(PublicToolLoan.objects.filter(
        makerspace_id=product.makerspace_id, request__makerspace_id=product.makerspace_id,
    ).filter(
        Q(request_id__in=requests) | Q(Exists(matching_item)) | Q(Exists(matching_asset))
        | Q(target_type="product", target_id=product.pk) | Q(target_type="asset", target_id__in=assets.values("pk")),
    ).select_related("request", "request__issued_by", "request__issue_evidence", "request__requester")
        .order_by("-checked_out_at", "-pk")[:limit])


def _product_qr_scan_events(product, *, limit=None):
    asset_ids = product.assets.filter(makerspace_id=product.makerspace_id).values("pk")
    qrs = QrCode.objects.filter(makerspace_id=product.makerspace_id).filter(
        Q(target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
        | Q(target_type=QrCode.TargetType.ASSET, target_id__in=asset_ids),
    )
    scans = QrScanEvent.objects.filter(makerspace_id=product.makerspace_id, qr_code__in=qrs)
    return _qr_scan_events(scans, limit=limit, newest=True)


def _evidence_events_for_requests(requests):
    events = []
    for request in requests:
        if request.issue_evidence_id:
            events.append(_event("issue_evidence", request.issued_at or request.issue_evidence.created_at, request.issued_by, request.issue_evidence_id, {"request_id": request.pk, "remark": request.issue_remark}, evidence_id=request.issue_evidence_id))
    return events


def _asset_groups(product, events):
    grouped = defaultdict(list)
    for event in events:
        asset_id = event["detail"].get("asset_id")
        if asset_id is not None:
            grouped[asset_id].append(event)
    assets = InventoryAsset.objects.filter(
        product=product, makerspace_id=product.makerspace_id, pk__in=grouped,
    ).order_by("asset_tag", "pk")
    return [{"asset_id": asset.pk, "asset_tag": asset.asset_tag, "serial_number": asset.serial_number,
             "status": asset.status, "events": grouped[asset.pk]} for asset in assets]


def _quantity_summary(items, loans):
    return {
        "loan_count": len({item.request_id for item in items}),
        "direct_loan_count": len(loans),
        "issued_quantity": sum(item.issued_quantity for item in items),
        "returned_quantity": sum(item.returned_quantity for item in items),
        "damaged_quantity": sum(item.damaged_quantity for item in items),
        "missing_quantity": sum(item.missing_quantity for item in items),
        "active_quantity": sum(item.issued_quantity - item.returned_quantity - item.damaged_quantity - item.missing_quantity for item in items),
    }
