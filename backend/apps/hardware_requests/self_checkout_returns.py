"""Evidence-backed member return workflow."""

from django.utils.translation import gettext
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.boxes.models import QrScanEvent
from apps.evidence.finalization import charge_storage_once
from apps.evidence.consumption import mark_consumed
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.direct_loan_returns import validate_evidence_upload
from apps.hardware_requests.models import PublicProblemReport, PublicToolLoan, ReturnEvent
from apps.hardware_requests import kit_checklists as kits
from apps.hardware_requests.return_helpers import remaining_quantity
from apps.hardware_requests.return_helpers import finalize_return_status
from apps.hardware_requests.self_checkout_evidence import _lock_unused_evidence, _public_evidence, replayed_handover
from apps.hardware_requests.self_checkout_helpers import _locked_qr, _return_request_items
from apps.hardware_requests.workflow_errors import InvalidTransition, RequestValidationError, RequesterBlocked
from apps.inventory import availability
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import is_servable
from apps.notifications.emit import emit_notification


def validate_return_remark(remark):
    remark = str(remark or "").strip()
    if not remark:
        raise RequestValidationError(gettext("Return remark is required."))
    return remark


def return_tool(
    makerspace,
    requester,
    payload,
    *,
    evidence_id,
    remark,
    report_problem=False,
    problem_note="",
    kit_checklist=None,
    contact=None,
    fingerprint="",
):
    """Return a self-checked-out tool; ``contact`` is an account-less borrower (#91).

    Account-less loans all share the space's principal, so with ``contact`` the loan
    must also carry the same confirmed-email key it was checked out under.
    """
    remark = validate_return_remark(remark)
    # Same ordering rule as checkout_tool: an unservable makerspace must not reach
    # evidence handling. Re-read for the same stale-instance reason; the locked recheck
    # inside the transaction remains the authority.
    if not is_servable(Makerspace.objects.get(pk=makerspace.pk)):
        raise RequestValidationError(gettext("Makerspace is not available."))
    evidence = _public_evidence(
        makerspace, requester, evidence_id, EvidencePhoto.EvidenceType.RETURN
    )
    finalized = validate_evidence_upload(evidence, label="Return")
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write", no_key=True)
        if not is_servable(makerspace):
            raise RequestValidationError(gettext("Makerspace is not available."))
        prior = replayed_handover(makerspace, requester.pk, evidence_id, fingerprint, returning=True)
        if prior is not None:
            return prior
        _lock_unused_evidence(evidence, issue=False)
        charge_storage_once(evidence, finalized.size)
        mark_consumed(evidence)
        qr = _locked_qr(makerspace, payload)
        loan = (
            PublicToolLoan.objects.select_for_update(of=("self", "request"))
            .select_related("request", "requester")
            .filter(
                makerspace=makerspace, qr_code=qr, status=PublicToolLoan.Status.CHECKED_OUT,
                source=PublicToolLoan.Source.PUBLIC_SELF_CHECKOUT,
            )
            .first()
        )
        if loan is None:
            if contact is None and PublicToolLoan.objects.filter(
                makerspace=makerspace, requester=requester, source=PublicToolLoan.Source.ADMIN_DIRECT,
                status=PublicToolLoan.Status.CHECKED_OUT,
            ).filter(Q(qr_code=qr) | Q(qr_ids__contains=[qr.pk])).exists():
                raise RequestValidationError(gettext("Return a staff handout at the desk."))
            raise InvalidTransition(gettext("This QR code is not currently checked out."))
        if loan.requester_id != requester.id or (
            contact is not None and loan.request.anonymous_payload_fingerprint != contact.key
        ):
            # persona-fx-lending F13: say what to do next, not only why.
            raise RequesterBlocked(gettext(
                "This tool was checked out by someone else. Bring it to the desk; staff can take it back for them."))

        resolutions = [{"item": item, "returned": remaining_quantity(item), "damaged": 0, "missing": 0}
                       for item in loan.request.items.all() if remaining_quantity(item) > 0]
        checklist = kits.record_return(requester, loan.request, evidence, resolutions, kit_checklist)
        remark = kits.checklist_remark(remark, checklist)
        _return_request_items(loan.request, quarantine=report_problem)
        ReturnEvent.objects.create(request=loan.request, makerspace=makerspace, box=loan.container,
                                   evidence=evidence, remark=remark, actor=requester, kit_checklist=checklist)
        if loan.asset_ids:
            assets = availability.return_loaned_assets(loan.asset_ids, makerspace.pk, quarantined=report_problem)
            if report_problem and len(assets) != len(loan.asset_ids):
                raise InvalidTransition(gettext("The issued units could not all be quarantined."))

        loan.status = PublicToolLoan.Status.RETURNED
        loan.returned_at = timezone.now()
        loan.return_evidence = evidence
        loan.return_notes = remark
        loan.save(update_fields=["status", "returned_at", "return_evidence", "return_notes"])
        request_action = finalize_return_status(loan.request, requester)
        audit.record(None if contact else requester, request_action, makerspace=makerspace,
                     target=loan.request, meta={"loan_id": loan.pk, "evidence_id": evidence.pk})
        QrScanEvent.objects.create(
            makerspace=makerspace,
            qr_code=qr,
            actor=requester,
            context=QrScanEvent.Context.RETURN,
            request=loan.request,
        )
        audit.record(
            None if contact else requester,
            "public_tool.returned",
            makerspace=makerspace,
            target=loan.request,
            meta={"qr_id": qr.id, "target": loan.target_label,
                  **({"handover_fingerprint": fingerprint} if fingerprint else {})},
        )
        if report_problem:
            report = PublicProblemReport.objects.create(
                makerspace=makerspace,
                loan=loan,
                request=loan.request,
                requester=requester,
                note=problem_note.strip(),
            )
            audit.record(
                None if contact else requester,
                "public_tool.problem_reported",
                makerspace=makerspace,
                target=report,
                meta={"loan_id": loan.pk, "request_id": loan.request_id,
                      "quarantined": list(loan.request.items.values("id", "product_id", "quarantined_quantity")),
                      "asset_ids": loan.asset_ids},
            )
            from .notifications_p2_reports import notify_report
            notify_report(report)
            emit_notification(
                makerspace,
                level="warning",
                event="problem_report.filed",
                title=gettext("Tool problem reported"),
                body=gettext('Problem report #{pk} filed for loan #{pk2}.').format(pk=report.pk, pk2=loan.pk),
            )
        if contact:
            contact.spend()
        from .notification_loan_lifecycle import notify
        notify(loan, loan.request.status, actor=None if contact else requester)
        return loan
