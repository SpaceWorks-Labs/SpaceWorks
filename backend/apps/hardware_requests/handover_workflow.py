from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.accounts import rbac
from apps.boxes.models import Box, BoxScan
from apps.evidence import storage
from apps.evidence.consumption import mark_consumed
from apps.evidence.finalization import charge_storage_once, lock_evidence_for_attachment
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests import guest_lending, loan_payments, notifications
from apps.hardware_requests.handover_boxes import (
    active_public_container_loan_exists,
    check_box_label,
    lock_issue_box,
    require_reviewed_box_free,
    unmatched_box_text,
)
from apps.hardware_requests.handover_issue_helpers import prepare_issue, record_issue_assets
from apps.hardware_requests.due_policy import effective_due
from apps.hardware_requests.loan_eligibility import require_no_overdue_block
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.self_checkout_models import PublicToolLoan
from apps.hardware_requests.workflow_errors import (
    BoxUnavailable,
    BoxValidationError,
    EvidenceNotUploaded,
    InvalidTransition,
    RequestValidationError,
)
from apps.hardware_requests.workflow_utils import constraint_name, lock_active_borrower, locked_request
from apps.inventory import availability
from apps.makerspaces.local_time import add_local_days
from apps.makerspaces.loan_policy import loan_days
from apps.separability import equipment_context_bridge as bridge
from apps.hardware_requests import kit_checklists as kits
from apps.audit.constants import REQUEST_ISSUED_ACTION


def assign_box(actor, request, box_code):
    with transaction.atomic():
        lock_makerspace(request.makerspace_id, role="write")
        locked = locked_request(request)
        if locked.status != HardwareRequest.Status.ACCEPTED:
            raise InvalidTransition(
                gettext("Cannot assign box for hardware request with status {status}.").format(
                    status=gettext(locked.get_status_display()).lower()), replay_code="request_state_changed",
            )

        box = Box.objects.select_for_update().filter(
            makerspace=locked.makerspace,
            code=box_code,
            is_active=True,
        ).first()
        if box is None:
            raise BoxValidationError(unmatched_box_text(
                locked.makerspace_id, box_code, gettext("Unknown or inactive box.")))

        check_box_label(box)
        require_reviewed_box_free(box, excluding=locked.pk)
        if active_public_container_loan_exists(box):
            raise BoxUnavailable(gettext("Box is already out on another loan."))

        locked.assigned_box = box
        locked.save(update_fields=["assigned_box", "updated_at"])
        scan = BoxScan.objects.create(
            makerspace=locked.makerspace,
            box=box,
            request=locked,
            actor=actor,
            context=BoxScan.Context.ISSUE,
        )
        audit.record(
            actor,
            "box.assigned",
            makerspace=locked.makerspace,
            target=locked,
            meta={"box_id": box.pk},
        )
        audit.record(
            actor,
            "box.scanned",
            makerspace=locked.makerspace,
            target=scan,
            meta={"box_id": box.pk, "request_id": locked.pk},
        )
        return locked


def issue_request(
    actor, request, evidence_id, remark="", asset_qr_payloads=None, rejects=None, kit_checklist=None,
    *, issue_quantities=None, short_reason="", expected_box_id=None,
):
    # Payment gate FIRST, then the QR/evidence Hard Rules: an unpaid blocking deposit is
    # reported before a missing photo, so staff are not asked for evidence of a handover
    # that cannot happen yet. It never refuses unless the makerspace opted into blocking.
    loan_payments.require_deposit_settled(request, actor)
    guest_lending.guest_issue_gate(request, actor)  # decision 223 (c): a pass holder's mode, waiver, deposit
    evidence = EvidencePhoto.objects.filter(
        pk=evidence_id,
        makerspace_id=request.makerspace_id,
        evidence_type=EvidencePhoto.EvidenceType.ISSUE,
    ).first()
    if evidence is None:
        raise RequestValidationError(gettext("Invalid issue evidence."), replay_code="evidence_invalid")
    if request.status != HardwareRequest.Status.ACCEPTED:
        raise InvalidTransition(
            gettext("Cannot issue hardware request with status {status}.").format(
                status=gettext(request.get_status_display()).lower()), replay_code="request_state_changed",
        )

    try:
        finalized = storage.finalize_upload(evidence, settings.EVIDENCE_MAX_BYTES)
    except storage.EvidenceObjectValidationError as exc:
        if exc.code == "missing":
            raise EvidenceNotUploaded(gettext("Issue evidence has not been uploaded.")) from exc
        raise RequestValidationError(
            gettext("Issue evidence is invalid or exceeds the size limit."), replay_code="evidence_invalid",
        ) from exc
    if finalized is None:
        raise EvidenceNotUploaded(gettext("Issue evidence has not been uploaded."))

    with transaction.atomic():
        lock_makerspace(request.makerspace_id, role="write")
        locked = locked_request(request)
        if locked.status != HardwareRequest.Status.ACCEPTED:
            raise InvalidTransition(
                gettext("Cannot issue hardware request with status {status}.").format(
                    status=gettext(locked.get_status_display()).lower()), replay_code="request_state_changed",
            )
        lock_active_borrower(locked.makerspace, locked.requester)
        guest_lending.guest_issue_gate(locked, actor)
        # Decision 2189: the borrower may have fallen overdue since submitting; refuse before anything changes.
        require_no_overdue_block(None if locked.anonymous_idempotency_key_fingerprint else locked.requester,
                                 locked.makerspace, contact_key=locked.anonymous_payload_fingerprint)
        assigned_box = lock_issue_box(locked, expected_box_id)
        if not lock_evidence_for_attachment(evidence.pk):
            raise RequestValidationError(gettext("Evidence has expired under the retention policy."),
                                         replay_code="evidence_invalid")
        # Promotion and byte validation happen before this domain transaction so its
        # request/evidence row locks never span S3 I/O. Quota remains charged at the
        # consuming workflow boundary and only for PUT-backed managed storage.
        charge_storage_once(evidence, finalized.size)
        mark_consumed(evidence)
        # Lock unit QR rows and assets before availability takes product locks.
        lines, rejections, reject_summary, assets = prepare_issue(
            locked, rejects or [], issue_quantities or {}, list(asset_qr_payloads or []),
        )
        if not any(line["issued"] for line in lines):
            raise RequestValidationError(
                gettext("Issue at least one unit or cancel the request instead."),
                code="nothing_to_issue",
            )
        short = any(line["released"] for line in lines)
        short_reason = short_reason.strip()
        if short and not 1 <= len(short_reason) <= 500:
            raise RequestValidationError(
                gettext("Provide a short-issue reason of up to 500 characters."),
                code="short_reason_required",
            )
        availability.enforce_request_borrow_limits(locked, lines=lines)
        availability.issue_items(
            locked, lines=lines, rejections=rejections,
            asset_moves=[(asset, status) for _item, _qr, asset, status in assets],
        )
        record_issue_assets(actor, locked, assets)
        checklist = kits.record_issue(actor, locked, assigned_box, kit_checklist)
        locked.issue_evidence = evidence
        locked.issue_remark = kits.checklist_remark(remark, checklist)
        locked.issued_by = actor
        locked.issued_at = timezone.now()
        if locked.return_due_at is None:
            # An event-linked loan is due back when its event ends (decision 214);
            # otherwise, and with Events off, the ordinary loan-days policy applies.
            locked.return_due_at = effective_due(locked.makerspace, bridge.event_return_due(locked, locked.issued_at) or add_local_days(
                locked.makerspace,
                locked.issued_at,
                loan_days(locked.makerspace, [item.product for item in locked.items.filter(issued_quantity__gt=0).select_related("product__category")]),
            ))
        # An on-site guest pass makes the loan due by the pass end, whatever the policy computed.
        locked.return_due_at = guest_lending.cap_due(locked.makerspace, locked.requester, locked.return_due_at, at=locked.issued_at)
        locked.status = HardwareRequest.Status.ISSUED
        try:
            locked.save(
                update_fields=[
                    "issue_evidence",
                    "issue_remark",
                    "issued_by",
                    "issued_at",
                    "return_due_at",
                    "status",
                    "updated_at",
                ]
            )
        except IntegrityError as exc:
            _raise_issue_conflict(exc)

        audit.record(
            actor,
            "evidence.attached",
            makerspace=locked.makerspace,
            target=evidence,
            meta={"request_id": locked.pk, "uploaded_by_id": evidence.uploaded_by_id},
        )
        for reject in reject_summary:
            audit.record(
                actor, "request.item_rejected_at_handover", makerspace=locked.makerspace,
                target=locked, meta=reject,
            )
        if short:
            audit.record(
                actor, "request.issued_short", makerspace=locked.makerspace, target=locked,
                meta={"short_reason": short_reason, "items": lines},
            )
        audit.record(
            actor, REQUEST_ISSUED_ACTION, makerspace=locked.makerspace, target=locked,
            meta={"box_id": locked.assigned_box_id, "evidence_id": evidence.pk, "rejects": reject_summary},
        )
        notifications.notify_request_issued(locked)
        request_id = locked.pk
        transaction.on_commit(lambda: loan_payments.on_request_issued(request_id, actor))
        return locked

def set_return_due(actor, request, return_due_at):
    with transaction.atomic():
        lock_makerspace(request.makerspace_id, role="write")
        locked = locked_request(request)
        if locked.status not in {
            HardwareRequest.Status.ACCEPTED,
            HardwareRequest.Status.ISSUED,
            HardwareRequest.Status.PARTIALLY_RETURNED,
        }:
            raise InvalidTransition(
                gettext("Cannot set return due time for hardware request with status {status}.").format(
                    status=gettext(locked.get_status_display()).lower())
            )
        previous = locked.return_due_at
        effective = guest_lending.cap_due(locked.makerspace, locked.requester, return_due_at, staff_entered=True)
        rbac.scope_by_action(actor, rbac.Action.ACCEPT_REQUEST, PublicToolLoan.objects.all()).filter(
            request=locked, status=PublicToolLoan.Status.CHECKED_OUT,
        ).update(due_at=effective)
        if previous == effective:
            return locked
        locked.return_due_at = effective
        locked.return_reminder_sent_at = None
        locked.save(
            update_fields=["return_due_at", "return_reminder_sent_at", "updated_at"]
        )
        receipt = audit.record(
            actor,
            "request.return_due_updated",
            makerspace=locked.makerspace,
            target=locked,
            meta={"old_due_at": previous.isoformat() if previous else None,
                  "return_due_at": effective.isoformat() if effective else None},
        )
        from .notification_outcomes import due_changed
        due_changed(locked, receipt)
        return locked


def _raise_issue_conflict(exc):
    constraint = constraint_name(exc)
    if constraint == "uniq_active_loan_per_box":
        raise BoxUnavailable(gettext("Box is already out on another loan.")) from exc
    if constraint and "issue_evidence" in constraint:
        raise RequestValidationError(gettext("Evidence already used."), replay_code="evidence_invalid") from exc
    raise InvalidTransition(gettext("Could not issue request due to a conflict.")) from exc
