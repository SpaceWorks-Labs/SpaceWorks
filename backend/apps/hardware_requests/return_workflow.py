from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils.translation import gettext

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.boxes.models import Box, BoxScan
from apps.evidence import storage
from apps.evidence.consumption import mark_consumed
from apps.evidence.finalization import charge_storage_once, lock_evidence_for_attachment
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests import notifications
from apps.hardware_requests.direct_loan_return_details import is_return_replay, return_operation
from apps.hardware_requests.handover_boxes import unmatched_box_reason, unmatched_box_text
from apps.hardware_requests.models import (
    PublicToolLoan,
    ReturnEvent,
)
from apps.hardware_requests.return_stale import refuse_stale
from apps.hardware_requests.return_helpers import (
    build_resolutions,
    finalize_return_status,
    flip_individual_asset_returns,
    write_accountability,
)
from apps.hardware_requests.workflow_errors import (
    EvidenceNotUploaded,
    InvalidTransition,
    ReturnValidationError,
)
from apps.hardware_requests.workflow_utils import locked_request
from apps.inventory import availability
from apps.inventory.availability_stock import product_stock, stock_changes
from apps.hardware_requests import kit_checklists as kits
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES


def return_items(actor, request, evidence_id, remark, box_code, resolutions, kit_checklist=None, *, capture_source="",
                 operation_key="", seen_outstanding=None):
    remark = str(remark or "").strip()
    if not remark:
        raise ReturnValidationError(gettext("Return remark is required."))
    # A client that lost the answer sends the return again: it is recorded once, whatever photo comes with it.
    operation = return_operation(operation_key, notes=remark, qr_payload=box_code, capture_source=capture_source,
                                 resolutions=resolutions, allow_partial=True, kit_checklist=kit_checklist)
    if is_return_replay(request, actor, operation):
        request.refresh_from_db()
        return request

    evidence = _return_evidence(request, evidence_id)
    _require_returnable(request)
    try:
        finalized = storage.finalize_upload(evidence, settings.EVIDENCE_MAX_BYTES)
    except storage.EvidenceObjectValidationError as exc:
        if exc.code == "missing":
            raise EvidenceNotUploaded(gettext("Return evidence has not been uploaded.")) from exc
        raise ReturnValidationError(
            gettext("Return evidence is invalid or exceeds the size limit."), replay_code="evidence_invalid",
        ) from exc
    if finalized is None:
        raise EvidenceNotUploaded(gettext("Return evidence has not been uploaded."))

    with transaction.atomic():
        lock_makerspace(request.makerspace_id, role="write")
        locked = locked_request(request)
        if is_return_replay(locked, actor, operation):
            return locked
        refuse_stale(actor, locked, seen_outstanding)
        _require_returnable(locked)
        # Lock the evidence row + reject a photo already consumed by a direct-loan
        # return. ReturnEvent.evidence (OneToOne) already blocks reviewed-request
        # reuse; this shared row lock serializes against the direct-loan return
        # path, which has no DB constraint spanning the two tables.
        if not lock_evidence_for_attachment(evidence.pk):
            raise ReturnValidationError(gettext("Evidence has expired under the retention policy."),
                                        replay_code="evidence_invalid")
        if PublicToolLoan.objects.filter(return_evidence=evidence).exists():
            raise ReturnValidationError(gettext("Return evidence has already been used."), replay_code="evidence_invalid")
        charge_storage_once(evidence, finalized.size)
        mark_consumed(evidence)
        box = _matching_box(locked, box_code)
        # The box code was matched, so its scan is evidence even when units were picked from a list.
        scan = _record_scan(actor, locked, box, capture_source)
        validated_resolutions = build_resolutions(locked, resolutions)
        checklist = kits.record_return(actor, locked, evidence, validated_resolutions, kit_checklist)

        stock_before = product_stock(
            locked.makerspace_id, [line["item"].product_id for line in validated_resolutions], lock=True,
        )
        availability.return_items(locked, validated_resolutions)
        event = _create_event(actor, locked, box, evidence, kits.checklist_remark(remark, checklist), checklist,
                              operation=operation)
        flip_individual_asset_returns(actor, locked, validated_resolutions, event)
        write_accountability(actor, locked, evidence, validated_resolutions)
        request_action = finalize_return_status(locked, actor)
        _audit_return(actor, locked, box, evidence, scan, request_action, capture_source,
                      event=event, resolutions=validated_resolutions, stock_before=stock_before)
        notifications.notify_request_returned(locked)
        return locked


def _return_evidence(request, evidence_id):
    evidence = EvidencePhoto.objects.filter(
        pk=evidence_id,
        makerspace_id=request.makerspace_id,
        evidence_type=EvidencePhoto.EvidenceType.RETURN,
    ).first()
    if evidence is None:
        raise ReturnValidationError(gettext("Invalid return evidence."), replay_code="evidence_invalid")
    return evidence


def _require_returnable(locked):
    if locked.status not in set(ACTIVE_LOAN_STATUSES):
        raise InvalidTransition(
            gettext("Cannot return hardware request with status {status}.").format(
                status=gettext(locked.get_status_display()).lower()), replay_code="request_state_changed",
        )


def _matching_box(locked, box_code):
    box = Box.objects.filter(makerspace=locked.makerspace, code=box_code).first()
    if box is None or box.pk != locked.assigned_box_id:
        text = unmatched_box_text(locked.makerspace_id, box_code, gettext("Scanned box does not match this loan."))
        raise ReturnValidationError(text, replay_code=unmatched_box_reason(text))
    return box


def _record_scan(actor, locked, box, capture_source):
    return BoxScan.objects.create(
        makerspace=locked.makerspace,
        box=box,
        request=locked,
        actor=actor,
        context=BoxScan.Context.RETURN,
        capture_source=capture_source,
    )

def _create_event(actor, locked, box, evidence, remark, checklist=None, *, operation=("", "")):
    try:
        return ReturnEvent.objects.create(
            request=locked,
            makerspace=locked.makerspace,
            box=box,
            evidence=evidence,
            remark=remark,
            kit_checklist=checklist or [],
            direct_operation_key=operation[0],
            direct_operation_digest=operation[1],
            actor=actor,
        )
    except IntegrityError as exc:
        raise ReturnValidationError(gettext("Evidence already used."), replay_code="evidence_invalid") from exc


def _audit_return(actor, locked, box, evidence, scan, request_action, capture_source, *,
                  event, resolutions, stock_before):
    audit.record(
        actor,
        request_action,
        makerspace=locked.makerspace,
        target=locked,
        meta={"box_id": box.pk, "evidence_id": evidence.pk, "capture_source": capture_source,
              "scan_id": scan.pk if scan is not None else None, "return_event_id": event.pk,
              "items": [
                  {"item_id": line["item"].pk, "product_id": line["item"].product_id,
                   "returned": line["returned"], "damaged": line["damaged"], "missing": line["missing"]}
                  for line in resolutions
              ],
              "stock": list(stock_changes(locked.makerspace_id, stock_before).values())},
    )
    audit.record(
        actor,
        "evidence.attached",
        makerspace=locked.makerspace,
        target=evidence,
        meta={"request_id": locked.pk, "uploaded_by_id": evidence.uploaded_by_id},
    )
    if scan is not None:
        audit.record(actor, "box.scanned", makerspace=locked.makerspace,
                     target=scan, meta={"box_id": box.pk, "request_id": locked.pk})
