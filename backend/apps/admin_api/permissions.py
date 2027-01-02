from django.http import Http404
from django.utils.translation import gettext
from rest_framework.permissions import BasePermission
from rest_framework.exceptions import PermissionDenied

from apps.accounts.staff_identity import has_staff_role, is_person
from apps.accounts import rbac
from apps.accounts.models import User
from apps.makerspaces.origin_scope import (
    object_in_staff_origin_scope,
    staff_origin_scope_allows,
)


def active_user(user):
    # `must_change_password` (the generated first-run credential) must NOT be able to reach
    # protected staff/admin endpoints over the API before rotating — only the
    # IsAuthenticated rotation path (/auth/change-password, /auth/me) stays open.
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and user.access_status == User.AccessStatus.ACTIVE
        and not getattr(user, "must_change_password", False)
    )


class IsActiveStaff(BasePermission):
    def has_permission(self, request, view):
        return active_user(getattr(request, "user", None)) and staff_origin_scope_allows(
            request,
            view,
        )

    def has_object_permission(self, request, view, obj):
        return object_in_staff_origin_scope(request, obj)


class IsActiveSuperAdmin(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return active_user(user) and (
            user.is_superuser or user.role == User.Role.SUPERADMIN
        ) and staff_origin_scope_allows(request, view)

    def has_object_permission(self, request, view, obj):
        return object_in_staff_origin_scope(request, obj)


def require_action(user, action, makerspace_id):
    if not rbac.can(user, action, makerspace_id):
        raise PermissionDenied()


def _row_space(row, field):
    space = row
    for part in field.split("__"):
        space = getattr(space, part)
    return space


def gate_local_action(user, action, queryset, *, field="makerspace_id", before=None, **lookup):
    """Resolve a row for staff of its space, then refuse exactly 403 without the action (593, 733).

    Staff (``has_staff_standing``) in the row's space but without ``action`` get 403 permission_denied;
    members, borrowers, non-staff grants, actors with no standing and rows that do not exist, keep the 404 (481/494). Call it BEFORE a
    narrower lookup (role scope, module gate, validation) so that lookup never decides the code.

    ``before(space_id)`` runs only on the 403 path, after standing is proven and before the refusal: pass the
    surface's module/feature guard so the 448 SurfaceOff 404 still answers ahead of the 403 (593, 622).
    """
    def deny(space):
        if before is not None:
            before(getattr(space, "pk", space))
        raise PermissionDenied()

    from apps.accounts.tenant_refusal import has_staff_standing
    row = rbac.scope_by_action_or_local_staff(user, action, queryset, field=field).filter(**lookup).first()
    if row is None:
        hidden = queryset.filter(**lookup).first()
        if hidden is not None and has_staff_standing(user, _row_space(hidden, field)):
            deny(_row_space(hidden, field))
        raise Http404
    if not rbac.can(user, action, _row_space(row, field)):
        deny(_row_space(row, field))
    return row


def deny_local(user, makerspace_id, *, before=None):
    """Refuse an actor who holds none of a surface's ANY-of actions: 403 with STAFF standing, else 404 (593(1), 733).

    The ANY-of twin of the refusal half of ``gate_local_action`` for guards that ask "holds at least one of these
    actions" (or "holds both"), where no single action can be handed to ``gate_local_action``. ``before`` runs on the
    403 path only, so the surface's module/feature 404 still answers first (673); no standing keeps the plain 404.
    """
    from apps.accounts.tenant_refusal import has_staff_standing
    if has_staff_standing(user, makerspace_id):
        if before is not None:
            before(makerspace_id)
        raise PermissionDenied()
    raise Http404


def gate_local_any_action(user, actions, queryset, *, field="makerspace_id", before=None, **lookup):
    """``gate_local_action`` for a surface admitted by ANY of ``actions``: missing row 404, standing without all 403."""
    row = queryset.filter(**lookup).first()
    if row is None:
        raise Http404
    space = _row_space(row, field)
    if not any(rbac.can(user, action, space) for action in actions):
        deny_local(user, getattr(space, "pk", space), before=before)
    return row


def gate_local_space(user, action, makerspace_id, module, *, queryset=None):
    """The makerspace named in a URL: no standing and unused id are the same bare 404 (593, 733), then the module."""
    from apps.makerspaces.guards import require_module
    from apps.makerspaces.models import Makerspace
    space = gate_local_action(
        user, action, Makerspace.objects.all() if queryset is None else queryset, field="id", pk=makerspace_id,
        before=None if module is None else lambda space_id: require_module(space_id, module))
    return space if module is None else require_module(space, module)


def require_user_access_mutation(actor, target):
    # A person holding staff roles is managed through the staff-role lifecycle, so the
    # community restrict/restore switch never silently removes someone's staff access.
    if not is_person(target) or has_staff_role(target):
        raise PermissionDenied(
            gettext("Staff and platform accounts cannot use community access changes.")
        )
