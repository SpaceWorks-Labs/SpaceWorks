"""Read-only authorization for loan commands and inventory reorder drafts."""

from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts import rbac
from apps.makerspaces.guards import require_feature, require_module

from .http_tenant_authority_types import WriteAuthority


def _reorder_draft(view, makerspace_id):
    from apps.inventory.models import InventoryProduct
    from apps.inventory.reorder_views import ReorderDraftSerializer, _makerspace
    from apps.procurement.access import can_manage_kind
    from apps.procurement.models import ToBuyItem

    request = view.request
    space = _makerspace(request.user, makerspace_id)
    payload = ReorderDraftSerializer(data=request.data)
    payload.is_valid(raise_exception=True)
    if not can_manage_kind(request.user, space.pk, ToBuyItem.Kind.HARDWARE):
        raise PermissionDenied()
    rows = rbac.scope_by_action(request.user, rbac.Action.EDIT_INVENTORY, InventoryProduct.objects.all())
    get_object_or_404(rows, makerspace=space, is_archived=False, pk=payload.validated_data["product_id"])


def _direct_issue(view, makerspace_id):
    from apps.hardware_requests.direct_loan_serializers import DirectLoanIssueSerializer
    from apps.hardware_requests.direct_loan_views import _borrower_for_makerspace, _makerspace_for_action, _require

    actor = view.request.user
    action = rbac.Action.ISSUE_DIRECT_LOAN
    space = _makerspace_for_action(actor, action, makerspace_id)
    require_feature(space, "inventory.self_checkout")
    _require(actor, action, space.pk)
    payload = DirectLoanIssueSerializer(data=view.request.data)
    payload.is_valid(raise_exception=True)
    _borrower_for_makerspace(space, payload.validated_data["borrower_id"], actor)


def _direct_return(view, makerspace_id):
    from apps.hardware_requests.direct_loan_views import STAFF_RETURNABLE_SOURCES, _require
    from apps.hardware_requests.models import PublicToolLoan
    from apps.makerspaces.origin_scope import origin_scoped_makerspace_id

    request = view.request
    origin = origin_scoped_makerspace_id(request)
    if origin is not None and origin != makerspace_id:
        raise NotFound()
    _require(request.user, rbac.Action.RETURN_REQUEST, makerspace_id)
    loan = get_object_or_404(
        PublicToolLoan.objects.select_related("makerspace"),
        pk=view.kwargs["pk"], makerspace_id=makerspace_id, source__in=STAFF_RETURNABLE_SOURCES,  # decision 2177
    )
    if loan.status != PublicToolLoan.Status.CHECKED_OUT:
        require_feature(loan.makerspace, "inventory.self_checkout")


def _waitlist_join(view, makerspace_id):
    from apps.hardware_requests import waitlist
    from apps.hardware_requests.loan_depth_views import WaitlistJoinSerializer, _member_space
    from apps.inventory.models import InventoryProduct

    request = view.request
    space = _member_space(request, makerspace_id)
    require_feature(space, waitlist.FEATURE)
    payload = WaitlistJoinSerializer(data=request.data)
    payload.is_valid(raise_exception=True)
    get_object_or_404(
        InventoryProduct.objects.filter(makerspace=space, is_public=True, is_archived=False),
        pk=payload.validated_data["product_id"],
    )
    waitlist.require_waitlist_member(request.user, space)


def _waitlist_leave(view, makerspace_id):
    from apps.hardware_requests.loan_depth_views import _member_space, _own
    from apps.hardware_requests.models_loans import LoanWaitlistEntry

    request = view.request
    space = _member_space(request, makerspace_id, gated=False)
    get_object_or_404(_own(request, LoanWaitlistEntry.objects.all(), space, "user"), pk=view.kwargs["pk"])
    require_module(space, "request_workflow")
    require_feature(space, "loans.enabled")


def _reservation_policy(view, makerspace_id):
    from apps.hardware_requests.loan_depth_views import ReservationPolicySerializer, _staff_space
    from apps.hardware_requests.models_loans import LoanReservationPolicy
    from apps.makerspaces.settings_authority import assert_setting_write

    request = view.request
    space = _staff_space(request, makerspace_id, rbac.Action.EDIT_INVENTORY)
    policy = LoanReservationPolicy.for_makerspace(space)
    payload = ReservationPolicySerializer(policy, data=request.data, partial=True)
    payload.is_valid(raise_exception=True)
    for key, value in payload.validated_data.items():
        if getattr(policy, key) != value:
            assert_setting_write(request.user, space, "inventory", key)


def _send_reminders(view, makerspace_id):
    from apps.hardware_requests.manual_reminder_views import reminder_scope

    space, rows, ids = reminder_scope(view.request, makerspace_id)
    if rows.filter(makerspace=space, pk__in=ids).count() != len(set(ids)):
        raise NotFound()


WRITE_AUTHORITIES = {
    ("admin-reorder-draft", "POST"): WriteAuthority(rbac.Action.EDIT_INVENTORY, _reorder_draft),
    ("hardware_requests:direct-loans", "POST"): WriteAuthority(rbac.Action.ISSUE_DIRECT_LOAN, _direct_issue),
    ("hardware_requests:direct-loan-return", "POST"): WriteAuthority(rbac.Action.RETURN_REQUEST, _direct_return),
    ("hardware_requests:member-loan-waitlist", "POST"): WriteAuthority("require_waitlist_member", _waitlist_join),
    ("hardware_requests:member-loan-waitlist-leave", "POST"): WriteAuthority("rbac.scope_by_borrower", _waitlist_leave),
    ("hardware_requests:staff-send-reminders", "POST"): WriteAuthority(rbac.Action.RETURN_REQUEST, _send_reminders),
    ("hardware_requests:admin-loan-reservation-policy", "PUT"): WriteAuthority(
        (rbac.Action.EDIT_INVENTORY, "assert_setting_write"), _reservation_policy,
    ),
}
