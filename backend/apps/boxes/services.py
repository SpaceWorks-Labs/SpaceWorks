from django.utils.translation import gettext
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import rbac
from apps.audit import services as audit
from apps.boxes.access import locked_qr_for_action
from apps.boxes.models import QrCode
from apps.core.lock_order import makerspace_write_boundary
from apps.hardware_requests.self_checkout_workflow import qr_has_active_loan
from apps.makerspaces.guards import require_module


def revoke_qr_code(actor, qr, *, inventory=False):
    tenant_ids = (qr.makerspace_id,)
    with makerspace_write_boundary(tenant_ids, role="write") as spaces:
        if inventory:
            require_module(spaces[qr.makerspace_id], "qr_management")
            qr = locked_qr_for_action(actor, rbac.Action.MANAGE_QR, pk=qr.pk, makerspace_id=qr.makerspace_id)
        else:
            qr = QrCode.objects.select_for_update().filter(pk=qr.pk, makerspace_id=qr.makerspace_id).first()
            if qr is None:
                raise ValidationError(gettext("QR code is no longer available. Refresh and try again."))
        if qr.status == QrCode.Status.REVOKED:
            raise ValidationError(gettext("QR code is already revoked."))
        if qr_has_active_loan(qr.makerspace, qr):
            raise ValidationError(gettext("Cannot revoke a QR code with an outstanding loan."))

        qr.status = QrCode.Status.REVOKED
        qr.revoked_at = timezone.now()
        qr.save(update_fields=["status", "revoked_at", "updated_at"])
        audit.record(actor, "qr.revoked", makerspace=qr.makerspace, target=qr)
        return qr
