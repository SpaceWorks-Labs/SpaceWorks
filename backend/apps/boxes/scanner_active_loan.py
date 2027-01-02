"""persona-fx-lending F5: tell staff who holds a scanned box or unit, so they can take the return from the scan.

Only for an actor who may take returns in the QR's space (`rbac.can(..., RETURN_REQUEST)`), and the borrower name is
masked exactly as the request queue masks it for a viewer without PII visibility. A tool lent by self-checkout or a
staff direct handout is tracked by its `PublicToolLoan` QR, never by a box or unit link, so it is looked up there too
and shown only when the actor may also see that loan's source (`loan_context_access`) and its borrower's member scope
(persona-fx-lending-r2 F5).
"""
from django.db.models import Q
from django.http import Http404

from apps.accounts import rbac
from apps.accounts.pii_presentation import MASK, pii_visible
from apps.boxes.models import QrCode
from apps.hardware_requests.asset_link_models import HardwareRequestItemAsset
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES
from apps.hardware_requests.display import requester_label
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
from apps.makerspaces.guards import SurfaceOff

SOURCES = {PublicToolLoan.Source.PUBLIC_SELF_CHECKOUT: "self_checkout", PublicToolLoan.Source.ADMIN_DIRECT: "direct"}


def active_loan_payload(user, qr):
    """`{request_id, loan_id, source, borrower_display, due_at}` for the loan holding this QR's tool, else None."""
    if not rbac.can(user, rbac.Action.RETURN_REQUEST, qr.makerspace_id):
        return None
    loan = _reviewed_loan(qr)
    if loan is not None:
        return _payload(user, qr, loan, loan_id=None, source="reviewed", due_at=loan.return_due_at)
    tool_loan = _tool_loan(user, qr)
    if tool_loan is None:
        return None
    return _payload(user, qr, tool_loan.request, loan_id=tool_loan.pk, source=SOURCES.get(tool_loan.source, "direct"),
                    due_at=tool_loan.due_at)


def _reviewed_loan(qr):
    loans = HardwareRequest.objects.filter(makerspace_id=qr.makerspace_id, status__in=ACTIVE_LOAN_STATUSES)
    if qr.target_type == QrCode.TargetType.BOX:
        return loans.filter(assigned_box_id=qr.target_id).order_by("pk").first()
    if qr.target_type == QrCode.TargetType.ASSET:
        held = HardwareRequestItemAsset.objects.filter(
            asset_id=qr.target_id, outcome=HardwareRequestItemAsset.Outcome.ISSUED,
        ).values("request_item__request_id")
        return loans.filter(pk__in=held).order_by("pk").first()
    return None


def _tool_loan(user, qr):
    """The checked-out self-checkout or direct loan bundling this QR (same match as `qr_has_active_loan`)."""
    from apps.hardware_requests.loan_context_access import authorized_request_queryset
    from apps.makerspaces.member_unit_scope import require_user_in_scope

    loan = (PublicToolLoan.objects.select_related("request", "makerspace")
            .filter(makerspace_id=qr.makerspace_id, status=PublicToolLoan.Status.CHECKED_OUT)
            .filter(Q(qr_code=qr) | Q(qr_ids__contains=[qr.pk])).order_by("pk").first())
    if loan is None:
        return None
    try:
        if not authorized_request_queryset(user, loan.makerspace).filter(pk=loan.request_id).exists():
            return None
        require_user_in_scope(user, loan.makerspace_id, loan.requester_id, rbac.Action.RETURN_REQUEST)
    except (SurfaceOff, Http404):
        return None
    return loan


def _payload(user, qr, request, *, loan_id, source, due_at):
    borrower = requester_label(request) if pii_visible(user, qr.makerspace_id) else MASK
    return {"request_id": request.pk, "loan_id": loan_id, "source": source, "borrower_display": borrower,
            "due_at": due_at}
