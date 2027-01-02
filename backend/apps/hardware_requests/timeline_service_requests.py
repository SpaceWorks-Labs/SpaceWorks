from django.db.models.functions import Coalesce

from apps.boxes.models import BoxScan, QrScanEvent
from apps.hardware_requests.display import requester_label
from apps.hardware_requests.models import (
    HardwareRequestItemAsset,
    PublicProblemReport,
    PublicToolLoan,
    RequesterAccountability,
    ReturnEvent,
)
from apps.hardware_requests.timeline_service_audit import (
    attach_evidence_retention,
    audit_events,
)
from apps.hardware_requests.timeline_service_names import hide_colleagues

DEFAULT_LIMIT = 200
MAX_LIMIT = 500
_KIND_ORDER = {
    "request_submitted": 10,
    "request_accepted": 20,
    "box_assigned": 30,
    "issue_evidence": 40,
    "box_scan": 50,
    "qr_scan": 60,
    "return_event": 70,
    "asset_outcome": 80,
    "accountability": 90,
    "problem_report": 100,
    "direct_loan": 110,
    "audit": 120,
}


def build_request_timeline(hardware_request, *, limit=DEFAULT_LIMIT, actor=None):
    # The first limit + 1 rows of each event kind suffice to sort the page and detect truncation.
    cap = limit + 1
    assets = HardwareRequestItemAsset.objects.filter(request_item__request=hardware_request).select_related(
        "asset", "request_item__product",
    ).order_by(Coalesce("returned_at", "issued_at"), "pk")[:cap]
    events = [
        _event(
            "request_submitted",
            hardware_request.created_at,
            None,
            hardware_request.pk,
            {"request_id": hardware_request.pk, "status": hardware_request.status,
             "requester": requester_label(hardware_request, viewer=actor)},
        )
    ]
    if hardware_request.accepted_at:
        events.append(_event("request_accepted", hardware_request.accepted_at, hardware_request.accepted_by, hardware_request.pk, {"request_id": hardware_request.pk}))
    # The assignment is dated by its scan; the row's updated_at moves with every later return or due-date edit.
    assigned = BoxScan.objects.filter(
        request=hardware_request, box_id=hardware_request.assigned_box_id, context=BoxScan.Context.ISSUE,
    ).select_related("actor").order_by("-created_at", "-pk").first() if hardware_request.assigned_box_id else None
    if assigned:
        events.append(
            _event(
                "box_assigned",
                assigned.created_at,
                assigned.actor,
                hardware_request.assigned_box_id,
                {"request_id": hardware_request.pk, "box_id": hardware_request.assigned_box_id, "box_label": hardware_request.assigned_box.label},
            )
        )
    if hardware_request.issue_evidence_id:
        events.append(
            _event(
                "issue_evidence",
                hardware_request.issued_at or hardware_request.issue_evidence.created_at,
                hardware_request.issued_by,
                hardware_request.issue_evidence_id,
                {"request_id": hardware_request.pk, "remark": hardware_request.issue_remark},
                evidence_id=hardware_request.issue_evidence_id,
            )
        )
    events.extend(_box_scan_events(hardware_request.pk, limit=cap))
    events.extend(_qr_scan_events(QrScanEvent.objects.filter(request=hardware_request), limit=cap))
    events.extend(_return_events(hardware_request.pk, limit=cap))
    events.extend(_asset_link_event(link.request_item, link) for link in assets)
    events.extend(_accountability_events(hardware_request.pk, limit=cap))
    events.extend(_problem_report_events(hardware_request, limit=cap))
    events.extend(audit_events(hardware_request, _event, actor, limit=cap))
    response = _response("request_id", hardware_request.pk, events, limit)
    hide_colleagues(response["events"], actor, hardware_request.makerspace_id, borrower_id=hardware_request.requester_id)
    attach_evidence_retention(response["events"])
    return response


def _event(kind, at, actor, source_id, detail, *, evidence_id=None):
    return {"kind": kind, "at": at, "actor": _actor_payload(actor), "detail": {"id": source_id, **detail}, "evidence_id": evidence_id, "_sort_id": source_id or 0}


def _actor_payload(actor):
    """`id` never leaves the page: `hide_colleagues` decides by it who is named, and takes it out."""
    if actor is None:
        return None
    return {"id": actor.pk, "username": actor.username, "role": actor.role}


def _response(id_key, id_value, events, limit):
    ordered, truncated = _ordered(events, limit)
    return {id_key: id_value, "limit": limit, "truncated": truncated, "events": ordered}


def _ordered(events, limit, *, newest=False, keep=None):
    """One page of events, oldest first. ``newest`` keeps the latest ones, and always those ``keep`` names."""
    rows = [event for event in events if event["at"] is not None]
    rows.sort(key=lambda event: (event["at"], _KIND_ORDER.get(event["kind"], 999), event["_sort_id"]))
    truncated = len(rows) > limit
    for event in rows:
        event.pop("_sort_id", None)
    if newest:
        pinned = {id(event) for event in rows if keep and keep(event)}
        others = [event for event in rows if id(event) not in pinned]
        room = max(limit - len(pinned), 0)
        chosen = pinned | {id(event) for event in (others[-room:] if room else [])}
        return [event for event in rows if id(event) in chosen], truncated
    return rows[:limit], truncated


def _box_scan_events(request_ids, *, limit=None):
    scans = (BoxScan.objects.filter(request_id__in=_ids(request_ids)).select_related("actor", "box")
             .order_by("created_at", "pk")[:limit])
    return [
        _event("box_scan", scan.created_at, scan.actor, scan.pk, {"request_id": scan.request_id, "box_id": scan.box_id, "box_label": scan.box.label, "context": scan.context})
        for scan in scans
    ]


def _qr_scan_events(queryset, *, limit=None, newest=False):
    order = ("-created_at", "-pk") if newest else ("created_at", "pk")
    scans = queryset.select_related("actor", "qr_code").order_by(*order)[:limit]
    return [
        _event(
            "qr_scan",
            scan.created_at,
            scan.actor,
            scan.pk,
            {"request_id": scan.request_id, "qr_id": scan.qr_code_id, "target_type": scan.qr_code.target_type, "target_id": scan.qr_code.target_id, "context": scan.context},
        )
        for scan in scans
    ]


def _return_events(request_ids, *, limit=None, newest=False):
    order = ("-created_at", "-pk") if newest else ("created_at", "pk")
    rows = (ReturnEvent.objects.filter(request_id__in=_ids(request_ids)).select_related("actor", "box")
            .order_by(*order)[:limit])
    return [
        _event(
            "return_event",
            row.created_at,
            row.actor,
            row.pk,
            {"request_id": row.request_id, "box_id": row.box_id, "box_label": row.box.label if row.box_id else "", "remark": row.remark},
            evidence_id=row.evidence_id,
        )
        for row in rows
    ]


def _asset_link_events(items):
    return [_asset_link_event(item, link) for item in items for link in item.asset_links.all()]


def _asset_link_event(item, link):
    return _event(
        "asset_outcome", link.returned_at or link.issued_at, None, link.pk,
        {"request_id": item.request_id, "request_item_id": item.pk,
         "product_id": item.product_id, "product_name": item.product.name,
         "asset_id": link.asset_id, "asset_tag": link.asset.asset_tag,
         "serial_number": link.asset.serial_number, "outcome": link.outcome},
    )


def _accountability_events(request_ids, *, limit=None, newest=False, matching=None):
    order = ("-created_at", "-pk") if newest else ("created_at", "pk")
    rows = RequesterAccountability.objects.filter(request_id__in=_ids(request_ids))
    if matching is not None:
        rows = rows.filter(matching)
    rows = rows.select_related("created_by", "request_item__product").order_by(*order)[:limit]
    return [
        _event(
            "accountability",
            row.created_at,
            row.created_by,
            row.pk,
            {"request_id": row.request_id, "request_item_id": row.request_item_id,
             "product_id": row.request_item.product_id if row.request_item_id else None,
             "product_name": row.request_item.product.name if row.request_item_id else "Container kit",
             "issue_type": row.issue_type, "quantity": row.quantity, "description": row.description},
            evidence_id=row.evidence_photo_id,
        )
        for row in rows
    ]


def _problem_report_events(hardware_request, *, limit=None):
    try:
        loan = hardware_request.public_tool_loan
    except PublicToolLoan.DoesNotExist:
        return []
    rows = PublicProblemReport.objects.filter(loan=loan).select_related("resolved_by").order_by("created_at", "pk")[:limit]
    return [
        _event("problem_report", row.created_at, None, row.pk, {"request_id": row.request_id, "loan_id": row.loan_id, "note": row.note, "resolved_at": row.resolved_at, "resolved_by": _actor_payload(row.resolved_by)})
        for row in rows
    ]


def _ids(value):
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]
