from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.evidence.models import EvidencePhoto
from apps.evidence.consumption import mark_consumed
from apps.evidence.finalization import charge_storage_once, lock_evidence_for_attachment
from apps.hardware_requests.direct_loan_returns import validate_evidence_upload
from apps.hardware_requests.models import HardwareRequest, PublicProblemReport, RequesterAccountability
from apps.hardware_requests.workflow_errors import InvalidTransition, RequestValidationError, ReturnValidationError
from apps.hardware_requests.workflow_utils import locked_request
from apps.inventory import availability
from apps.inventory.models import InventoryAsset, TrackingMode


ACCOUNTABILITY_OUTCOMES = {
    PublicProblemReport.Outcome.DAMAGED: RequesterAccountability.IssueType.DAMAGED,
    PublicProblemReport.Outcome.MISSING: RequesterAccountability.IssueType.MISSING,
    PublicProblemReport.Outcome.NEEDS_FIX: RequesterAccountability.IssueType.DAMAGED,
}
ASSET_STATUS_OUTCOMES = {
    PublicProblemReport.Outcome.DAMAGED: InventoryAsset.Status.DAMAGED,
    PublicProblemReport.Outcome.MISSING: InventoryAsset.Status.LOST,  # same bucket as the quantity path (lost)
    PublicProblemReport.Outcome.NEEDS_FIX: InventoryAsset.Status.MAINTENANCE,
}


def triage_problem_report(report, actor, *, outcome, resolutions, note, evidence_id=None, idempotent=False):
    note = str(note or "").strip()
    if report.resolved_at is not None:
        if idempotent:
            return report
        raise InvalidTransition(gettext("Problem report has already been triaged."))
    evidence = _evidence(report, evidence_id)
    finalized = (
        validate_evidence_upload(evidence, label="Triage") if evidence is not None else None
    )
    with transaction.atomic():
        lock_makerspace(report.makerspace_id, role="write")
        locked = (
            PublicProblemReport.objects.select_for_update(of=("self",))
            .select_related("loan", "request", "requester", "makerspace")
            .get(pk=report.pk)
        )
        if locked.resolved_at is not None:
            if idempotent:
                return locked
            raise InvalidTransition(gettext("Problem report has already been triaged."))

        # The request lock takes the borrower's account, which comes before evidence rows.
        locked.request = locked_request(locked.request)
        if finalized is not None:
            if not lock_evidence_for_attachment(evidence.pk):
                raise RequestValidationError(
                    gettext("Evidence has expired under the retention policy.")
                )
            charge_storage_once(evidence, finalized.size)
            mark_consumed(evidence)
        items = list(locked.request.items.select_for_update(of=("self",))
                     .select_related("product").order_by("product_id", "pk"))
        quantities = _validated_resolutions(items, resolutions) if outcome != PublicProblemReport.Outcome.NO_ISSUE else {}
        movements = []
        for item in items:
            quantity = quantities.get(item.pk, 0)
            if not (quantity or item.quarantined_quantity):
                continue
            held = item.quarantined_quantity
            movement = _settle_stock(actor, locked, item, outcome, quantity) if held else {}
            availability.settle_report_line(item, outcome, quantity)
            if quantity:
                _write_accountability(actor, locked, outcome, item, quantity, note, evidence)
            movements.append({"item_id": item.pk, "product_id": item.product_id,
                              "from_quarantine": min(held, quantity), "released_to_available": max(held - quantity, 0),
                              **movement})

        if outcome in {PublicProblemReport.Outcome.DAMAGED, PublicProblemReport.Outcome.MISSING}:
            from .workflow import close_returned_with_issue
            if locked.request.status == HardwareRequest.Status.RETURNED:
                close_returned_with_issue(locked.request, actor, problem_report_id=locked.pk)
        locked.outcome = outcome
        locked.triage_note = note
        locked.resolved_at = timezone.now()
        locked.resolved_by = actor
        locked.save(update_fields=["outcome", "triage_note", "resolved_at", "resolved_by"])
        receipt = audit.record(
            actor,
            "problem_report.triaged",
            makerspace=locked.makerspace,
            target=locked,
            meta={
                "outcome": outcome,
                "quantities": [{"item_id": pk, "quantity": quantity} for pk, quantity in quantities.items()],
                "movements": movements,
                "loan_id": locked.loan_id,
                "request_id": locked.request_id,
                "evidence_id": evidence.id if evidence else None,
                "uploaded_by_id": evidence.uploaded_by_id if evidence else None,
            },
        )
        if idempotent:
            audit.record(actor, "public_problem.resolved", makerspace=locked.makerspace,
                         target=locked, meta={"loan_id": locked.loan_id})
        from .notification_outcomes import triaged
        triaged(locked, receipt)
        return locked


def _evidence(report, evidence_id):
    if evidence_id in (None, ""):
        return None
    try:
        evidence_pk = int(evidence_id)
    except (TypeError, ValueError) as exc:
        raise RequestValidationError(gettext("Invalid evidence.")) from exc
    evidence = EvidencePhoto.objects.filter(
        pk=evidence_pk,
        makerspace=report.makerspace,
    ).first()
    if evidence is None:
        raise RequestValidationError(gettext("Invalid evidence."))
    return evidence


def _validated_resolutions(items, resolutions):
    if not resolutions:
        raise ReturnValidationError(gettext("At least one item must be triaged."))
    by_id = {item.pk: item for item in items}
    quantities = {}
    for entry in resolutions:
        item_id = entry["item_id"]
        item = by_id.get(item_id)
        if item is None or item_id in quantities:
            raise ReturnValidationError(gettext("Invalid problem report item."))
        quantity = entry["quantity"]
        # A legacy report can record liability, but it never consumes shelf stock.
        returned = item.returned_quantity
        if not 0 < quantity <= min(item.quarantined_quantity or returned, returned):
            raise ReturnValidationError(gettext("Triage quantity exceeds returned units for this item."))
        quantities[item_id] = quantity
    return quantities


def _settle_stock(actor, report, item, outcome, quantity):
    if item.product.tracking_mode != TrackingMode.INDIVIDUAL:
        return availability.settle_report_quantity(item, quantity, outcome)
    assets = list(InventoryAsset.objects.select_for_update().filter(
        pk__in=report.loan.asset_ids, makerspace_id=report.makerspace_id, product_id=item.product_id,
        status=InventoryAsset.Status.MAINTENANCE,
    ).order_by("pk"))
    if len(assets) != item.quarantined_quantity:
        raise ReturnValidationError(gettext("The reported units are no longer all in quarantine."))
    movements = []
    for index, asset in enumerate(assets):
        target = ASSET_STATUS_OUTCOMES[outcome] if index < quantity else InventoryAsset.Status.AVAILABLE
        availability.move_asset_status(asset, target, settling_report=True)
        movement = {"asset_id": asset.pk, "before": InventoryAsset.Status.MAINTENANCE, "after": target}
        movements.append(movement)
        audit.record(actor, "asset.problem_report_triaged", makerspace=report.makerspace,
                     target=asset, meta={"request_id": report.request_id, "problem_report_id": report.pk, **movement})
    return {"assets": movements}


def _write_accountability(actor, report, outcome, item, quantity, note, evidence):
    issue_type = ACCOUNTABILITY_OUTCOMES[outcome]
    RequesterAccountability.objects.create(
        requester=report.requester,
        request=report.request,
        request_item=item,
        makerspace=report.makerspace,
        issue_type=issue_type,
        description=note,
        evidence_photo=evidence,
        quantity=quantity,
        created_by=actor,
    )
    audit.record(
        actor,
        f"item.{issue_type}",
        makerspace=report.makerspace,
        target=item,
        meta={
            "request_id": report.request_id,
            "problem_report_id": report.id,
            "outcome": outcome,
            "evidence_id": evidence.id if evidence else None,
            "quantity": quantity,
        },
    )
