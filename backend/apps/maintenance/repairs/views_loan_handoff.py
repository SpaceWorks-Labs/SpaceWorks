"""Staff routes: a loan's damaged return lines, their repairs, and the handoff itself.

Both answer 404 while `inventory.repairs` is off (no handoff option; the return is long
done and unaffected) and 403 `out_of_scope` to staff who neither manage items nor review
requests (`accept_request`); a reviewer may hand off but reads no repair detail. Every row
is read through the actor's makerspace scope first.
"""

from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.fields import DateTimeField
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveStaff

from . import loan_handoff
from .serializers_loan_handoff import (
    LoanRepairHandoffResultSerializer, LoanRepairHandoffSerializer, LoanRepairsSerializer,
)
from .views_common import ERRORS, TAGS, space_for


def _issues(lines):
    from apps.maintenance.models import IssueEvent, IssueReport, RepairPart
    return {row.return_line_id: row for row in IssueReport.objects.filter(return_line__in=lines)
            .select_related("payout_entry", "work_order__machine", "work_order__product", "work_order__asset", "work_order__space")
            .prefetch_related(Prefetch("parts", queryset=RepairPart.objects.order_by("created_at", "id")),
                              Prefetch("events", queryset=IssueEvent.objects.filter(kind="payout")))}


def _to_buy(actor, space, issues):
    from apps.procurement import access
    from apps.procurement.models import ToBuyItem
    ids = {part.to_buy_item_id for issue in issues for part in issue.parts.all() if part.to_buy_item_id}
    if not ids:
        return {}
    rows = access.scope_items(ToBuyItem.objects.filter(pk__in=ids), actor, space.pk)
    return {row.pk: row for row in rows.select_related("machine_type", "created_by", "purchaser")
            .prefetch_related("receipts__uploaded_by")}


def _payload(lines, issues, *, detail, opening_labels=None):
    out = []
    for line in lines:
        asset = loan_handoff.damaged_asset(line)
        labels = opening_labels
        if labels is None:
            product = line.request_item.product if line.request_item_id else None
            labels = {"product_name": getattr(product, "name", ""), "asset_tag": getattr(asset, "asset_tag", "")}
        out.append({"accountability_id": line.pk, "request_item_id": line.request_item_id,
                    "product_name": labels["product_name"], "quantity": line.quantity,
                    "asset_id": getattr(asset, "pk", None), "asset_tag": labels["asset_tag"],
                    "remark": loan_handoff.return_remark(line), "evidence_id": line.evidence_photo_id,
                    "handed_off": line.pk in issues, "issue": issues.get(line.pk) if detail else None})
    return out


def _context(request, space, lines):
    issues = _issues(lines)
    detail = loan_handoff.is_manager(request.user, space)  # reviewers see only that a repair exists
    context = {"request": request, "to_buy": _to_buy(request.user, space, issues.values()) if detail else {}}
    return _payload(lines, issues, detail=detail), context


def _handoff_issue(issue, receipt):
    """Project the issue and order as opened by the handoff."""
    from apps.maintenance.models import IssueReport, WorkOrder
    from apps.maintenance.views_work_orders import WorkOrderSerializer

    order = None
    if issue.work_order_id:
        work = issue.work_order
        initial = receipt.get("work_order_initial_updated_at")
        updated_at = parse_datetime(initial) if initial else work.created_at
        opened = WorkOrder(pk=work.pk, makerspace=work.makerspace, subject_type=work.subject_type,
                           product_id=work.product_id, asset_id=work.asset_id, title=issue.title.strip(), description=issue.description, created_at=work.created_at,
                           updated_at=updated_at)
        serializer = WorkOrderSerializer(opened)
        serializer.fields.pop("subject_label")
        order = {**serializer.data, "subject_label": receipt["subject_label"]}
    return {"id": issue.pk, "state": IssueReport.State.TRIAGED, "title": issue.title,
            "priority": WorkOrder.Priority.NORMAL, "quote_state": IssueReport.QuoteState.NONE,
            "quote_amount": None, "quote_currency": "", "payout_entry_id": None, "payout_amount": None,
            "payout_currency": "", "parts": [], "to_buy_items": [], "work_order": order,
            "created_at": DateTimeField().to_representation(issue.created_at), "fixed_at": None, "closed_at": None}


class LoanRepairsView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="A loan's damaged return lines and their repairs (parts, To-Buy, cost)",
                   responses={200: LoanRepairsSerializer, **ERRORS})
    def get(self, request, makerspace_id, request_id):
        space = space_for(request.user, makerspace_id)
        loan_handoff.require_manager(request.user, space)
        loan = get_object_or_404(loan_handoff.loans(request.user, space), pk=request_id)
        lines, context = _context(request, space, list(loan_handoff.damaged_lines(space, loan.pk)))
        return Response(LoanRepairsSerializer({"request_id": loan.pk, "lines": lines}, context=context).data)

    @extend_schema(tags=TAGS, summary="Hand a damaged return line off to repairs (idempotent per line)",
                   description="A linked loan-to-repair write: requires a staff session, never a bearer token "
                               "or API client. For the note's author or a caller allowed to read it, a different "
                               "note for the same return line returns 409 operation_conflict. An authorized retry "
                               "returns the original handoff details allowed by current permissions.",
                   request=LoanRepairHandoffSerializer, auth=[{"jwtAuth": []}],
                   responses={201: LoanRepairHandoffResultSerializer, 200: LoanRepairHandoffResultSerializer,
                              **ERRORS})
    def post(self, request, makerspace_id, request_id):
        # Decision 216 item 18: linked mutations are session-only (reads stay token-readable).
        if getattr(request, "api_client", None) or getattr(request, "person_credential", None):
            raise PermissionDenied(gettext("This endpoint requires a staff session."))
        space = space_for(request.user, makerspace_id)
        loan_handoff.require_manager(request.user, space)
        body = LoanRepairHandoffSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        line_id = body.validated_data["accountability_id"]
        line, issue, created, receipt, detail = loan_handoff.hand_off(
            request.user, space, request_id, line_id, note=body.validated_data["note"])
        lines = _payload([line], {line.pk: issue}, detail=False, opening_labels=receipt)
        data = LoanRepairHandoffResultSerializer(
            {"created": created, "issue_id": issue.pk, "line": lines[0]}).data
        if detail:
            data["line"]["issue"] = _handoff_issue(issue, receipt)
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
