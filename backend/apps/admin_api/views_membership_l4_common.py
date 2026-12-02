"""Shared lookups for the L4 staff routes: rbac-scoped, switch-gated, 404 when off.

A makerspace route resolves the space through `_makerspace` (visibility, then the action,
403 when visible but not allowed); a membership route scopes the row through
`rbac.scope_by_action`, so another space's row is 404, never 403. Both then require the
route's `membership.*` switch (404 when off, #95).
"""
from django.http import Http404

from apps.accounts import rbac
from apps.admin_api.permissions import deny_local
from apps.admin_api.views_member_memberships import _makerspace
from apps.makerspaces.membership_features import require_membership_feature
from apps.makerspaces.models import MakerspaceMembership

MANAGE = rbac.Action.MANAGE_MEMBERS


def _row_or_hidden(actor, queryset, pk, action):
    """The scoped row, else the unscoped one flagged hidden (to be refused), else 404 (593(1), 744)."""
    row = rbac.scope_by_action(actor, action, queryset).filter(pk=pk).first()
    if row is not None:
        return row, False
    row = queryset.filter(pk=pk).first()
    if row is None:
        raise Http404
    return row, True


def _refuse_hidden(actor, space, action, feature_gate):
    """Hidden row: staff without ``action`` get 403 AFTER the feature gate; everyone else a plain 404.

    ``feature_gate`` (the route's feature switch) runs only on the 403 path, once standing is proven. Run first, it
    would hand an actor with no standing the typed ``feature_disabled`` body for a row that exists and the plain
    not-found body for one that does not.
    """
    if not rbac.can(actor, action, space.pk):
        deny_local(actor, space.pk, before=feature_gate)
    raise Http404


def staff_space(actor, makerspace_id, feature, action=MANAGE):
    return require_membership_feature(_makerspace(actor, makerspace_id, action), feature)


def staff_membership(actor, pk, feature, action=MANAGE):
    membership, hidden = _row_or_hidden(
        actor, MakerspaceMembership.objects.select_related("makerspace", "user"), pk, action)
    if hidden:
        _refuse_hidden(actor, membership.makerspace, action,
                       lambda _space_id: require_membership_feature(membership.makerspace, feature))
    require_membership_feature(membership.makerspace, feature)
    from apps.makerspaces.member_unit_scope import require_member_in_scope
    require_member_in_scope(actor, membership, action)  # parity O-B1: a unit-scoped actor's out-of-scope member is 404
    return membership


def scoped_row(actor, queryset, pk, feature, action=MANAGE):
    row, hidden = _row_or_hidden(actor, queryset.select_related("makerspace"), pk, action)
    if hidden:
        _refuse_hidden(actor, row.makerspace, action,
                       lambda _space_id: require_membership_feature(row.makerspace, feature))
    require_membership_feature(row.makerspace, feature)
    return row
