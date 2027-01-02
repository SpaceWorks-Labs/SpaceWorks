"""Container admission for reviewed and QR-based loans."""

from django.utils.translation import gettext

from apps.boxes.access import inventory_qr_codes, revoked_label_text
from apps.boxes.models import Box, BoxScan, QrCode
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
from apps.hardware_requests.workflow_errors import BoxUnavailable, RequestValidationError
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES


def reviewed_box_holder(box, *, excluding=None, include_accepted=True):
    statuses = list(ACTIVE_LOAN_STATUSES)
    if include_accepted:
        statuses.append(HardwareRequest.Status.ACCEPTED)
    return HardwareRequest.objects.filter(
        makerspace_id=box.makerspace_id,
        assigned_box=box,
        status__in=statuses,
    ).exclude(pk=excluding).order_by("pk").values_list("pk", flat=True).first()


def require_reviewed_box_free(box, *, excluding=None, reveal_holder=True, include_accepted=True):
    holder = reviewed_box_holder(box, excluding=excluding, include_accepted=include_accepted)
    if holder is not None:
        if not reveal_holder:
            raise BoxUnavailable(gettext("Box is already assigned to an open request."))
        raise BoxUnavailable(gettext("Box is already assigned to open request #{request_id}. Scan or choose a different box.").format(
            request_id=holder,
        ))


def active_public_container_loan_exists(box):
    return PublicToolLoan.objects.filter(
        makerspace_id=box.makerspace_id, container=box, status=PublicToolLoan.Status.CHECKED_OUT,
    ).exists()


def unmatched_box_text(space_id, code, otherwise):
    """A box code that names no box here: an old label of a box says that it was revoked (journeys-leads-2 L1)."""
    old = inventory_qr_codes().filter(makerspace_id=space_id, payload=code, target_type=QrCode.TargetType.BOX,
                                      status=QrCode.Status.REVOKED).exists()
    return revoked_label_text() if old else otherwise


def unmatched_box_reason(text):
    """What a kiosk is told beside `text`: a replaced label is not a wrong box (journeys-leads-2-r3 F4)."""
    return "qr_revoked" if text == revoked_label_text() else "box_mismatch"


def check_box_label(box):
    # Box.code is the legacy label. Some legacy boxes have no QrCode row,
    # but a registered label must remain active and linked to this box.
    codes = inventory_qr_codes(QrCode.objects.select_for_update()).filter(makerspace_id=box.makerspace_id)
    label = codes.filter(payload=box.code).first()
    if label is None:
        label = codes.filter(target_type=QrCode.TargetType.BOX, target_id=box.pk).order_by("-pk").first()
    if label is not None and (
        label.status != QrCode.Status.ACTIVE
        or label.target_type != QrCode.TargetType.BOX
        or label.target_id != box.pk
    ):
        raise BoxUnavailable(gettext("The assigned box QR label is revoked or no longer linked to this box."))


def lock_issue_box(request, expected_box_id):
    if expected_box_id is not None and expected_box_id != request.assigned_box_id:
        raise BoxUnavailable(gettext("The assigned box changed. Confirm the current box before issuing."))
    if not request.assigned_box_id or not BoxScan.objects.filter(
        request=request, box_id=request.assigned_box_id, context=BoxScan.Context.ISSUE,
    ).exists():
        raise RequestValidationError(gettext("Box scan required before issue."), replay_code="box_scan_required")
    box = Box.objects.select_for_update().filter(
        pk=request.assigned_box_id, makerspace_id=request.makerspace_id, is_active=True,
    ).first()
    if box is None:
        raise BoxUnavailable(gettext("The assigned box is no longer active."))
    check_box_label(box)
    # Older data can contain duplicate accepted assignments. The first valid
    # handover may proceed; all later handovers see its committed issued hold.
    require_reviewed_box_free(box, excluding=request.pk, include_accepted=False)
    if active_public_container_loan_exists(box):
        raise BoxUnavailable(gettext("Box is already out on another loan."))
    return box
