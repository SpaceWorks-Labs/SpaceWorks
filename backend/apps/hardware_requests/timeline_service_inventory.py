from collections import defaultdict

from django.db.models import CharField, Exists, F, OuterRef, Q
from django.db.models.fields.json import DataContains
from django.db.models.functions import Cast, Coalesce, JSONArray

from apps.accounts import rbac
from apps.boxes.models import QrCode, QrScanEvent
from apps.hardware_requests.display import requester_label
from apps.hardware_requests.models import HardwareRequestItem, HardwareRequestItemAsset, PublicToolLoan
from apps.hardware_requests.timeline_service_names import hide_colleagues
from apps.hardware_requests.timeline_service_requests import (
    DEFAULT_LIMIT,
    _accountability_events,
    _asset_link_event,
    _event,
    _ordered,
    _qr_scan_events,
    _return_events,
)
from apps.inventory.models import InventoryAsset, TrackingMode
from apps.makerspaces.member_unit_scope import is_narrowed, narrow_user_queryset


def build_inventory_chain_of_custody(product, *, limit=DEFAULT_LIMIT, actor=None):
    lines = (
        HardwareRequestItem.objects.filter(product=product, request__makerspace_id=product.makerspace_id).filter(Q(request__accepted_at__isnull=False) | Q(issued_quantity__gt=0))
        .select_related("request", "request__requester", "request__accepted_by", "request__issued_by", "request__issue_evidence", "request__public_tool_loan", "product")
    )
    lines = _in_unit(lines, actor, product, "request__requester_id")
    # A line never issued has no issue date: it goes last, so it cannot push a real handover off the page.
    items = list(lines.order_by(F("request__issued_at").desc(nulls_last=True), "-request__created_at", "-pk")[:limit])
    # Whoever holds it now is named however long ago they took it.
    held = list(lines.filter(issued_quantity__gt=F("returned_quantity") + F("damaged_quantity") + F("missing_quantity")))
    shown = {item.pk for item in items}
    items += [item for item in held if item.pk not in shown]
    requests = {item.request_id: item.request for item in items}
    loans = _product_public_loans(product, requests, limit, actor)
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
    links = list(links)
    still_out = HardwareRequestItemAsset.objects.filter(
        request_item_id__in=items_by_id, asset__product_id=product.pk, asset__makerspace_id=product.makerspace_id,
        outcome=HardwareRequestItemAsset.Outcome.ISSUED,
    ).exclude(pk__in=[link.pk for link in links]).select_related("asset")
    events.extend(_asset_link_event(items_by_id[link.request_item_id], link) for link in [*links, *still_out])
    for loan in loans:
        events.extend(_direct_loan_events(loan, actor))
    if request_ids:
        events.extend(_return_events(request_ids, limit=limit + 1, newest=True))
        events.extend(_accountability_events(
            request_ids, limit=limit + 1, newest=True,
            matching=Q(request_item__product=product, makerspace_id=product.makerspace_id),
        ))
    events.extend(_product_qr_scan_events(product, actor, limit=limit + 1))
    events.extend(_evidence_events_for_requests(requests.values()))
    # Custody asks who has it now: a long history keeps its newest events, still oldest first.
    on_loan = {item.request_id for item in held}
    on_loan |= {loan.request_id for loan in loans if loan.status == PublicToolLoan.Status.CHECKED_OUT}
    ordered, truncated = _ordered(events, limit, newest=True, keep=lambda event: (
        event["detail"].get("request_id") in on_loan
        and (event["kind"] in ("request_accepted", "direct_loan") or event["detail"].get("outcome") == "issued")))
    hide_colleagues(ordered, actor, product.makerspace_id)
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


def _in_unit(rows, actor, product, borrower):
    """Staff limited to one unit read the loans of its people only, as in the lending history (2204, 2301)."""
    return narrow_user_queryset(rows, actor, product.makerspace_id, borrower, rbac.Action.VIEW_AUDIT)


def _product_public_loans(product, requests, limit, actor=None):
    matching_item = HardwareRequestItem.objects.filter(request_id=OuterRef("request_id"), product=product)
    assets = product.assets.filter(makerspace_id=product.makerspace_id)
    matching_asset = assets.filter(
        Q(DataContains(OuterRef("asset_ids"), JSONArray("pk")))
        | Q(DataContains(OuterRef("asset_ids"), JSONArray(Cast("pk", CharField())))),
    )
    loans = PublicToolLoan.objects.filter(
        makerspace_id=product.makerspace_id, request__makerspace_id=product.makerspace_id,
    ).filter(
        Q(request_id__in=requests) | Q(Exists(matching_item)) | Q(Exists(matching_asset))
        | Q(target_type="product", target_id=product.pk) | Q(target_type="asset", target_id__in=assets.values("pk")),
    ).select_related("request", "request__issued_by", "request__issue_evidence", "request__requester")
    loans = _in_unit(loans, actor, product, "requester_id")
    newest = list(loans.order_by("-checked_out_at", "-pk")[:limit])
    still_out = loans.filter(status=PublicToolLoan.Status.CHECKED_OUT).exclude(pk__in=[loan.pk for loan in newest])
    return newest + list(still_out)


def _product_qr_scan_events(product, actor=None, *, limit=None):
    asset_ids = product.assets.filter(makerspace_id=product.makerspace_id).values("pk")
    qrs = QrCode.objects.filter(makerspace_id=product.makerspace_id).filter(
        Q(target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
        | Q(target_type=QrCode.TargetType.ASSET, target_id__in=asset_ids),
    )
    scans = QrScanEvent.objects.filter(makerspace_id=product.makerspace_id, qr_code__in=qrs)
    if is_narrowed(actor, product.makerspace_id, rbac.Action.VIEW_AUDIT):  # a scan outside any loan names no borrower
        scans = scans.filter(request__isnull=True) | _in_unit(scans, actor, product, "request__requester_id")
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
