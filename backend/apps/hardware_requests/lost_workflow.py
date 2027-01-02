"""Declare an issued loan's tools lost (decision 2129, persona-fx-lending F3).

A tool that never comes back cannot be photographed at return, so this is not a return: it needs a
reason and a remark and no photo. The outstanding quantity moves issued -> lost through
`availability.return_items` (the same bucket a "missing" return uses), unit-tracked tools are marked
lost, one MISSING accountability row is written per line, and the request is finalized exactly as a
return finalizes it (`closed_with_issue` once nothing is left open). The row cites the loan's finalized
ISSUE photo -- proof the tool left with the borrower -- which is what a later lost charge may rely on.
Routed through `workflow.declare_lost`, the only place request state changes.
"""
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace
from apps.hardware_requests.models import HardwareRequestItemAsset, PublicToolLoan, RequesterAccountability
from apps.hardware_requests.return_helpers import _set_link_outcome, finalize_return_status, remaining_quantity
from apps.hardware_requests.return_workflow import _require_returnable
from apps.hardware_requests.workflow_errors import InvalidTransition, ReturnValidationError
from apps.hardware_requests.workflow_utils import locked_request
from apps.inventory import availability
from apps.inventory.availability_stock import product_stock, stock_changes
from apps.inventory.models import InventoryAsset, TrackingMode

LOST_REASONS = ("not_returned", "reported_lost", "stolen", "other")
MAX_REMARK = 1000


def declare_lost(actor, request, *, reason, remark, item_ids=None):
    remark = str(remark or "").strip()
    if reason not in LOST_REASONS:
        raise ReturnValidationError(gettext("Choose why the tool is lost."))
    if not remark:
        raise ReturnValidationError(gettext("Add a remark: what happened and who was contacted."))
    if len(remark) > MAX_REMARK:
        raise ReturnValidationError(gettext("Keep the remark under 1000 characters."))
    with transaction.atomic():
        lock_makerspace(request.makerspace_id, role="write")
        locked = locked_request(request)
        _require_returnable(locked)
        _refuse_tool_loan(locked)
        lines = _outstanding_lines(locked, item_ids)
        stock_before = product_stock(locked.makerspace_id, [item.product_id for item, _ in lines], lock=True)
        availability.return_items(locked, [
            {"item": item, "returned": 0, "damaged": 0, "missing": quantity, "asset_outcomes": []}
            for item, quantity in lines
        ])
        now = timezone.now()
        for item, quantity in lines:
            if item.product.tracking_mode == TrackingMode.INDIVIDUAL:
                _mark_units_lost(actor, locked, item, now)
            _write_lost_row(actor, locked, item, quantity, reason, remark)
        request_action = finalize_return_status(locked, actor)
        audit.record(actor, request_action, makerspace=locked.makerspace, target=locked, meta={
            "declared_lost": True, "reason": reason, "remark": remark,
            "evidence_id": locked.issue_evidence_id,
            "items": [{"item_id": item.pk, "product_id": item.product_id, "returned": 0, "damaged": 0,
                       "missing": quantity} for item, quantity in lines],
            "stock": list(stock_changes(locked.makerspace_id, stock_before).values()),
        })
        return locked


def _refuse_tool_loan(locked):
    """Self-checkout and direct handouts are tracked by a PublicToolLoan, which this path cannot close: declaring one
    lost would close the request while the loan, its QR and its reminders stay "on loan" (persona-fx-lending-r2 F4).
    Declare-lost for those loans is post-1.0 work; until then they are refused under the lock, and the message points to
    the staff return under Direct handouts, which takes self-checkout loans too (decision 2177, persona-fx-lending-r3 F3)."""
    if PublicToolLoan.objects.filter(request=locked).exists():
        raise InvalidTransition(gettext(
            "This tool was lent by self-checkout or a direct handout. Record its return under Direct handouts, "
            "with a return photo and a remark."))


def _outstanding_lines(locked, item_ids):
    items = list(locked.items.select_for_update(of=("self",)).select_related("product").order_by("pk"))
    wanted = None if item_ids is None else {int(item_id) for item_id in item_ids}
    lines = [(item, remaining_quantity(item)) for item in items
             if remaining_quantity(item) > 0 and (wanted is None or item.pk in wanted)]
    if wanted is not None and wanted - {item.pk for item, _ in lines}:
        raise ReturnValidationError(gettext("Only lines still out on this loan can be declared lost."))
    if not lines:
        raise ReturnValidationError(gettext("Nothing on this loan is still out."))
    return lines


def _mark_units_lost(actor, locked, item, now):
    links = HardwareRequestItemAsset.objects.select_for_update().select_related("asset").filter(
        request_item=item, outcome=HardwareRequestItemAsset.Outcome.ISSUED).order_by("asset_id")
    for link in links:
        _set_link_outcome(link, HardwareRequestItemAsset.Outcome.LOST, InventoryAsset.Status.LOST, None, now)
        audit.record(actor, "asset.lost", makerspace=locked.makerspace, target=link.asset,
                     meta={"request_id": locked.pk, "product_id": link.asset.product_id, "declared_lost": True})


def _write_lost_row(actor, locked, item, quantity, reason, remark):
    row = RequesterAccountability.objects.create(
        requester=locked.requester, request=locked, request_item=item, makerspace=locked.makerspace,
        issue_type=RequesterAccountability.IssueType.MISSING, description=f"{reason}: {remark}",
        evidence_photo_id=locked.issue_evidence_id, quantity=quantity, created_by=actor,
    )
    audit.record(actor, "item.missing", makerspace=locked.makerspace, target=item, meta={
        "request_id": locked.pk, "evidence_id": locked.issue_evidence_id, "quantity": quantity,
        "accountability_id": row.pk, "declared_lost": True, "reason": reason,
    })
    return row
