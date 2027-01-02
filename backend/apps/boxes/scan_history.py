"""The scan history of a product, an asset or a box, as one reader may see it (unit-scope-wider-6 F4).

A self-checkout writes the borrower as the scanner. Staff limited to one unit read the scans of their own people's
requests and the scans outside any request, as in the chain of custody; an account they may not know stays blank.
"""
from apps.accounts import rbac
from apps.boxes.models import BoxScan, QrCode, QrScanEvent
from apps.makerspaces.member_unit_scope import is_narrowed, narrow_user_queryset
from apps.makerspaces.staff_limits import visible_user_ids

ACTION = rbac.Action.VIEW_INVENTORY


def _rows(scans, prefix, source, visible, limit):
    """`visible` = the account ids the reader may know, None = all of them."""
    return [{
        "id": f"{prefix}{scan.id}", "source": source, "context": scan.context,
        "actor": scan.actor_id if visible is None or scan.actor_id in visible else None,
        "created_at": scan.created_at,
    } for scan in scans.order_by("-created_at", "-pk")[:limit]]


def _visible(actor, space_id):
    ids = visible_user_ids(actor, space_id, ACTION)
    return None if ids is None else ids | {actor.pk}


def _qr_scans(actor, space_id, target_type, target_id):
    scans = QrScanEvent.objects.filter(
        makerspace_id=space_id, qr_code__target_type=target_type, qr_code__target_id=target_id)
    if is_narrowed(actor, space_id, ACTION):  # before the limit, or other units' scans would use it up
        scans = scans.filter(request__isnull=True) | narrow_user_queryset(
            scans, actor, space_id, "request__requester_id", ACTION)
    return scans


def qr_history(actor, space_id, target_type, target_id, limit=500):
    """The newest QR scans of a product or an asset."""
    return _rows(_qr_scans(actor, space_id, target_type, target_id), "qr-", "qr_scan",
                 _visible(actor, space_id), limit)


def box_history(actor, box, limit=100):
    """The newest scans of a box. A box scan is always a staff member's, so it stays, whoever borrowed."""
    space_id, visible = box.makerspace_id, _visible(actor, box.makerspace_id)
    scans = _rows(_qr_scans(actor, space_id, QrCode.TargetType.BOX, box.id), "qr:", "qr_scan_event", visible, limit)
    scans += _rows(BoxScan.objects.filter(makerspace_id=space_id, box=box), "box:", "box_scan", visible, limit)
    return sorted(scans, key=lambda scan: scan["created_at"], reverse=True)[:limit]
