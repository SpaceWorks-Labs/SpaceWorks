from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.boxes.access import inventory_qr_codes
from apps.boxes.models import QrCode, QrScanEvent
from apps.boxes.qr_lookup import pick_scanned
from apps.evidence import storage
from apps.evidence.consumption import mark_consumed
from apps.evidence.finalization import charge_storage_once, lock_evidence_for_attachment
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.direct_loan_audit import record_item_logs
from apps.hardware_requests.direct_loan_return_details import (
    apply_asset_outcomes, is_return_replay, release_resolved_holds, return_operation, should_record_return_scan,
)
from apps.hardware_requests.models import PublicToolLoan, ReturnEvent
from apps.hardware_requests.return_stale import refuse_stale
from apps.hardware_requests.return_helpers import (
    build_resolutions,
    finalize_return_status,
    remaining_quantity,
    write_accountability,
)
from apps.hardware_requests.workflow_errors import (
    EvidenceNotUploaded,
    InvalidTransition,
    RequestValidationError,
    ReturnValidationError,
)
from apps.inventory import availability
from apps.inventory.models import TrackingMode
from apps.hardware_requests import kit_checklists as kits
from apps.audit.constants import REQUEST_PARTIALLY_RETURNED_ACTION


def return_direct_loan(
    loan,
    actor,
    evidence_id,
    notes,
    resolutions,
    *,
    qr_payload="",
    kit_checklist=None,
    capture_source="",
    allow_partial=False,
    operation_key="",
    seen_outstanding=None,
):
    notes = str(notes or "").strip()
    if not notes:
        raise RequestValidationError(gettext("Return notes are required."))
    operation = return_operation(operation_key, notes=notes, qr_payload=qr_payload,
                                 capture_source=capture_source, resolutions=resolutions,
                                 allow_partial=allow_partial, kit_checklist=kit_checklist)
    if is_return_replay(loan, actor, operation):
        loan.refresh_from_db()
        return loan
    evidence = EvidencePhoto.objects.select_related("uploaded_by").filter(
        pk=evidence_id,
        makerspace_id=loan.makerspace_id,
        evidence_type=EvidencePhoto.EvidenceType.RETURN,
    ).first()
    # Any colleague with the upload right here may have taken it (decisions 2261, 2276), never the borrower.
    if evidence is None or evidence.uploaded_by_id != actor.pk and not rbac.can(
            evidence.uploaded_by, rbac.Action.UPLOAD_EVIDENCE, loan.makerspace_id):
        raise RequestValidationError(gettext("Invalid return evidence."), replay_code="evidence_invalid")
    if loan.status != PublicToolLoan.Status.CHECKED_OUT:
        raise InvalidTransition(gettext("Direct loan is not currently checked out."), replay_code="loan_state_changed")

    finalized = validate_evidence_upload(evidence, label="Return")

    with transaction.atomic():
        # Renewals, issues and both return paths take the tenant lock first. This
        # serializes changes to the linked request/loan and storage accounting.
        lock_makerspace(loan.makerspace_id, role="write")
        locked = (
            PublicToolLoan.objects.select_for_update(of=("self",))
            .select_related("container", "makerspace", "request")
            .get(pk=loan.pk)
        )
        if is_return_replay(locked, actor, operation):
            return locked
        refuse_stale(actor, locked.request, seen_outstanding)
        if locked.status != PublicToolLoan.Status.CHECKED_OUT:
            raise InvalidTransition(gettext("Direct loan is not currently checked out."), replay_code="loan_state_changed")
        if not lock_evidence_for_attachment(evidence.pk):
            raise ReturnValidationError(gettext("Evidence has expired under the retention policy."),
                                        replay_code="evidence_invalid")
        if (
            PublicToolLoan.objects.filter(return_evidence=evidence).exists()
            or ReturnEvent.objects.filter(evidence=evidence).exists()
        ):
            raise ReturnValidationError(gettext("Evidence already used."), replay_code="evidence_invalid")
        charge_storage_once(evidence, finalized.size)
        mark_consumed(evidence)
        return_qr = _return_scan_qr(locked, qr_payload)
        outstanding = [
            item
            for item in locked.request.items.select_related("product").all()
            if remaining_quantity(item) > 0
        ]
        validated = build_resolutions(locked.request, resolutions) if outstanding else []
        if outstanding and not allow_partial:
            _require_full_resolution(locked.request, validated)
        checklist = kits.record_return(actor, locked.request, evidence, validated, kit_checklist)
        notes = kits.checklist_remark(notes, checklist)
        event = _create_return_event(actor, locked, evidence, notes, checklist, operation=operation)
        resolved_assets = set()
        if outstanding:
            availability.return_items(locked.request, validated)
            for resolution in validated:
                item = resolution["item"]
                if item.product.tracking_mode == TrackingMode.INDIVIDUAL:
                    resolved_assets.update(apply_asset_outcomes(actor, locked, item, resolution, event))
            write_accountability(actor, locked.request, evidence, validated)
        elif resolutions:
            raise ReturnValidationError(gettext("This direct loan has no outstanding units to resolve."))
        record_scan = return_qr is not None and should_record_return_scan(return_qr, validated, resolved_assets)
        request_action = finalize_return_status(locked.request, actor)

        if request_action == REQUEST_PARTIALLY_RETURNED_ACTION:
            release_resolved_holds(locked, resolved_assets)
        else:
            _close_loan(locked, evidence, notes)
        audit.record(actor, request_action, makerspace=locked.makerspace, target=locked.request,
                     meta={"loan_id": locked.pk, "evidence_id": evidence.pk, "return_event_id": event.pk,
                           "units": sum(line["returned"] + line["damaged"] + line["missing"] for line in validated)})
        if record_scan:
            QrScanEvent.objects.create(
                makerspace=locked.makerspace,
                qr_code=return_qr,
                actor=actor,
                context=QrScanEvent.Context.RETURN,
                capture_source=capture_source,
                request=locked.request,
            )
        record_item_logs(
            actor, "admin_direct.returned", locked.makerspace, locked.request, locked, resolutions=validated,
        )
        audit.record(
            actor,
            "evidence.attached",
            makerspace=locked.makerspace,
            target=evidence,
            meta={"request_id": locked.request_id, "return_event_id": event.pk,
                  "uploaded_by_id": evidence.uploaded_by_id},
        )
        from .notification_loan_lifecycle import notify
        notify(locked, locked.request.status, actor=actor)
        return locked


def _require_full_resolution(request, validated):
    resolved_by_item = {
        resolution["item"].pk: (
            resolution["returned"] + resolution["damaged"] + resolution["missing"]
        )
        for resolution in validated
    }
    for item in request.items.select_related("product").all():
        remaining = remaining_quantity(item)
        if remaining <= 0:
            continue
        if resolved_by_item.get(item.pk) != remaining:
            raise ReturnValidationError(
                gettext("Direct loan returns must resolve every outstanding unit.")
            )


def _close_loan(loan, evidence, notes):
    loan.status = PublicToolLoan.Status.RETURNED
    loan.returned_at = timezone.now()
    loan.return_evidence = evidence
    loan.return_notes = notes
    try:
        with transaction.atomic():
            loan.save(update_fields=["status", "returned_at", "return_evidence", "return_notes"])
    except IntegrityError as exc:
        raise ReturnValidationError(gettext("Evidence already used."), replay_code="evidence_invalid") from exc


def _create_return_event(actor, locked, evidence, notes, checklist, *, operation):
    try:
        with transaction.atomic():
            return ReturnEvent.objects.create(
                request=locked.request,
                makerspace=locked.makerspace,
                box=locked.container,
                evidence=evidence,
                remark=notes,
                kit_checklist=checklist,
                direct_operation_key=operation[0],
                direct_operation_digest=operation[1],
                actor=actor,
            )
    except IntegrityError as exc:
        raise ReturnValidationError(gettext("Evidence already used."), replay_code="evidence_invalid") from exc


def _return_scan_qr(loan, qr_payload):
    expected_ids = [int(qr_id) for qr_id in (loan.qr_ids or [])]
    if not expected_ids and loan.qr_code_id:
        expected_ids = [loan.qr_code_id]
    qr_payload = str(qr_payload or "").strip()
    if not expected_ids and loan.container_id:
        container_qr = (
            QrCode.objects.select_for_update()
            .filter(
                makerspace=loan.makerspace,
                target_type=QrCode.TargetType.BOX,
                target_id=loan.container_id,
                status=QrCode.Status.ACTIVE,
            )
            .first()
        )
        if container_qr is not None:
            expected_ids = [container_qr.id]

    rows = inventory_qr_codes(QrCode.objects.select_for_update()).filter(makerspace=loan.makerspace)
    if expected_ids:
        if not qr_payload:
            raise RequestValidationError(gettext("Return QR scan is required."), replay_code="qr_mismatch")
        qr = pick_scanned(rows, qr_payload)
        if qr is None or qr.pk not in expected_ids:
            raise RequestValidationError(gettext("Scanned QR does not match this direct loan."), replay_code="qr_mismatch")
        if qr.status != QrCode.Status.ACTIVE:
            raise RequestValidationError(gettext("QR code is not active for this makerspace."), replay_code="qr_revoked")
        return qr

    if not qr_payload:
        return None
    qr = pick_scanned(rows.filter(status=QrCode.Status.ACTIVE), qr_payload)
    if qr is None:
        raise RequestValidationError(gettext("QR code is not active for this makerspace."), replay_code="qr_revoked")
    return qr


def validate_evidence_upload(evidence, *, label):
    try:
        result = storage.finalize_upload(evidence, settings.EVIDENCE_MAX_BYTES)
    except storage.EvidenceObjectValidationError as exc:
        if exc.code == "missing":
            raise EvidenceNotUploaded(f"{label} evidence has not been uploaded.") from exc
        raise ReturnValidationError(
            gettext("{label} evidence is invalid or exceeds the size limit.").format(label=label),
            replay_code="evidence_invalid",
        ) from exc
    if result is None:
        raise EvidenceNotUploaded(f"{label} evidence has not been uploaded.")
    return result
