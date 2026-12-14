from rest_framework.permissions import BasePermission

from apps.admin_api.permissions import gate_local_any_action
from apps.makerspaces.guards import require_feature
from apps.makerspaces.models import Makerspace
from apps.makerspaces.platform import feature_enabled

from apps.accounts import rbac
from apps.accounts.models import User
from apps.makerspaces.origin_scope import staff_origin_scope_allows
from apps.tenant_rls.context import bind, current
from apps.tenant_rls.wrapper import release_connections


def _active_authenticated(user):
    return bool(
        getattr(user, "is_authenticated", False)
        and user.access_status == User.AccessStatus.ACTIVE
        and not getattr(user, "must_change_password", False)
    )


class CanReviewRequest(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not _active_authenticated(user) or not staff_origin_scope_allows(request, view):
            return False

        actions = (rbac.Action.ACCEPT_REQUEST, rbac.Action.REJECT_REQUEST)
        if rbac.makerspaces_for_actions(user, *actions):
            return True
        if current() is None:
            return False

        # The target binding can hide the caller's grants in other spaces. Check
        # the caller's authority alone so foreign and missing requests reach the
        # same scoped 404. The binding is restored before the view reads the request.
        release_connections()
        with bind(None):
            return bool(rbac.makerspaces_for_actions(user, *actions))


class CanViewHandoverQueue(BasePermission):
    """Accepted-requests (handover) queue: active staff who can issue somewhere.

    rbac.can() does not consider access_status, so a restricted/suspended staff user
    would otherwise pass a bare IsAuthenticated gate — this enforces active status too."""

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not _active_authenticated(user) or not staff_origin_scope_allows(request, view):
            return False
        return bool(rbac.makerspaces_for_action(user, rbac.Action.ISSUE_REQUEST))


class CanAssignBox(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not _active_authenticated(user) or not staff_origin_scope_allows(request, view):
            return False
        return bool(rbac.makerspaces_for_action(user, rbac.Action.ASSIGN_BOX))


class CanIssueRequest(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not _active_authenticated(user) or not staff_origin_scope_allows(request, view):
            return False
        return bool(rbac.makerspaces_for_action(user, rbac.Action.ISSUE_REQUEST))


class CanIssueDirectLoan(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not _active_authenticated(user) or not staff_origin_scope_allows(request, view):
            return False
        return bool(rbac.makerspaces_for_action(user, rbac.Action.ISSUE_DIRECT_LOAN))


class CanListOrIssueDirectLoan(CanIssueDirectLoan):
    def has_permission(self, request, view):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            return super().has_permission(request, view)
        return _active_authenticated(request.user) and staff_origin_scope_allows(request, view)


def scope_direct_loan_list(user, makerspace_id, queryset):
    from apps.hardware_requests.models import PublicToolLoan
    from apps.makerspaces.member_unit_scope import narrow_user_queryset

    issue, returns = rbac.Action.ISSUE_DIRECT_LOAN, rbac.Action.RETURN_REQUEST
    space = gate_local_any_action(
        user, (issue, returns), Makerspace.objects.all(), field="id", pk=makerspace_id,
        before=lambda pk: require_feature(pk, "inventory.self_checkout"),
    )
    can_issue = rbac.can(user, issue, space.pk)
    enabled = feature_enabled(space, "inventory.self_checkout")
    action = issue if can_issue and enabled else returns
    queryset = narrow_user_queryset(rbac.scope_by_action(user, action, queryset), user, space.pk,
                                    "requester_id", action)
    if not can_issue or not enabled:
        queryset = queryset.filter(status=PublicToolLoan.Status.CHECKED_OUT)
    if not enabled and not queryset.exists():
        require_feature(space, "inventory.self_checkout")
    return queryset


class CanReturnRequest(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not _active_authenticated(user) or not staff_origin_scope_allows(request, view):
            return False
        return bool(rbac.makerspaces_for_action(user, rbac.Action.RETURN_REQUEST))


class CanReturnDirectLoan(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not _active_authenticated(user):
            return False
        return bool(rbac.makerspaces_for_action(user, rbac.Action.RETURN_REQUEST))
