from django.utils.translation import gettext
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import rbac
from apps.audit import services as audit
from apps.boxes.access import locked_qr_for_action
from apps.boxes.models import Box, QrCode
from apps.core.lock_order import makerspace_write_boundary
from apps.hardware_requests.self_checkout_workflow import qr_has_active_loan
from apps.makerspaces.guards import require_module


def label_box(actor, box):
    """The box's working code; a box whose code was revoked gets a new one, like a tool (journeys-leads-2 L1).

    The caller locked the space and the box. The handover screens find a box by `Box.code`, so it moves to the
    new code; the revoked row keeps the old one for good. `updated_at` stays: an open edit of the box is no conflict.
    """
    # A box from before labels had their own rows: the label on it carries `Box.code` and stays valid.
    kept = {} if QrCode.objects.filter(payload=box.code).exists() else {"payload": box.code}
    qr, created = QrCode.objects.get_or_create(
        makerspace_id=box.makerspace_id, target_type=QrCode.TargetType.BOX, target_id=box.pk,
        status=QrCode.Status.ACTIVE, defaults={"created_by": actor, **kept},
    )
    if created:
        Box.objects.filter(pk=box.pk).update(code=qr.payload)
        audit.record(actor, "qr.box_recoded", makerspace=box.makerspace, target=box, meta={"qr_id": qr.pk})
    return qr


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
