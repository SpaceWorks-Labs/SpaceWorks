"""Shared lookups for the lane L5 staff routes: a servable space the actor may act in, and
the per-space capability switch (off answers 404, data kept -- #95)."""

from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.makerspaces.platform import feature_enabled
from apps.makerspaces.servability import servable_queryset


def require_capability(space, key):
    if not feature_enabled(space, key):
        raise NotFound({"detail": gettext("This feature is turned off for this space."), "code": "feature_disabled"})
    return space


def action_space(request, makerspace_id, action, feature=None):
    """The servable space when the actor holds `action` there (403 for local staff without it, 404 for outsiders)."""
    from apps.admin_api.permissions import gate_local_action
    # 593: local staff without the action get 403; no standing and missing spaces keep 404.
    space = gate_local_action(
        request.user, action, servable_queryset(), field="pk", pk=makerspace_id,
        before=(lambda sid: require_capability(get_object_or_404(servable_queryset(), pk=sid), feature))
        if feature else None)
    return require_capability(space, feature) if feature else space


def space_finance(request, makerspace_id, feature="finance.ledger"):
    """`finance_space` for records that belong to the space and to no member (expenses, receipts, balances):
    they cannot be narrowed to a unit, so a unit-limited reader is refused (decision 2204)."""
    from apps.makerspaces.member_unit_scope import allowed_user_ids

    space, view = finance_space(request, makerspace_id, feature)
    if allowed_user_ids(request.user, space.pk, "view_finance") is not None:
        reason = gettext("These records cover the whole space, and your role is limited to one unit.")
        error = PermissionDenied(reason)
        error.detail = {"code": "unit_scope_forbids", "detail": reason}
        raise error
    return space, view


def finance_space(request, makerspace_id, feature="finance.ledger"):
    """The servable space plus the actor's finance view; no finance area is 403 with standing, else 404 (593(1))."""
    from apps.admin_api.permissions import deny_local
    from apps.payments.finance_scope import finance_view

    space = get_object_or_404(servable_queryset(), pk=makerspace_id)
    view = finance_view(request.user, space.pk)
    if not view.any:
        deny_local(request.user, space.pk, before=(lambda _pk: require_capability(space, feature)) if feature else None)
    if feature:
        require_capability(space, feature)
    return space, view
