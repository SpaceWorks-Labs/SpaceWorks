"""Keep an immutable QR scan and its accountability entry in one transaction."""
from django.http import Http404

from apps.accounts import rbac
from apps.accounts.bare_lookup import get_or_bare_404
from apps.admin_api.permissions import require_action
from apps.audit import services as audit
from apps.boxes.models import QrCode, QrScanEvent
from apps.core.lock_order import makerspace_write_boundary
from apps.makerspaces.guards import require_module


def record_scan(actor, qr, context, *, module, request_id=None):
    with makerspace_write_boundary((qr.makerspace_id,), role="write") as spaces:
        require_module(spaces[qr.makerspace_id], module)
        try:
            actor.refresh_from_db()
        except type(actor).DoesNotExist:
            raise Http404 from None
        action = rbac.Action.VIEW_INVENTORY if module == "scanner" else rbac.Action.MANAGE_QR
        require_action(actor, action, qr.makerspace_id)
        qr = get_or_bare_404(
            QrCode.objects.select_for_update(), pk=qr.pk, makerspace_id=qr.makerspace_id,
            target_type=qr.target_type, target_id=qr.target_id, status=QrCode.Status.ACTIVE,
        )
        scan = QrScanEvent.objects.create(
            makerspace=qr.makerspace, qr_code=qr, actor=actor,
            context=context, request_id=request_id,
        )
        audit.record(actor, "qr.scanned", makerspace=qr.makerspace, target=qr,
                     meta={"context": scan.context, "scan_id": scan.id})
        return scan
