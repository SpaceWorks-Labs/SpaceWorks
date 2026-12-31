"""Parity O-B1: unit scope -- narrowing a STAFF member's local membership authority to one unit's subtree.

Unit scope is NOT an RBAC action. It never grants anything; it only removes rows from what a
`MakerspaceMembership`-derived staff role could already see or change. It is applied AFTER
`rbac.scope_by_action`, which stays the tenancy boundary (cross-tenant is 404 there).

Who is never narrowed (`unit_paths_for` returns None, "the whole space"):
* a superadmin;
* an actor whose authority for the action comes from an ORGANIZATION grant (grants confer actions across
  the space; `INVARIANTS.md` org-derived authority) -- pass `action` so a local scope is not lifted by an
  unrelated org grant;
* staff with no `StaffUnitScope` row;
* any space with `membership.units` or `membership.unit_scoped_staff` off (switch off = no narrowing).

Consumers:
* `unit_paths_for(actor, makerspace_id, action=None)` -> None | list[str] of path prefixes ("/3/9/").
* `narrow_memberships(queryset, actor, makerspace_id, action=None)` -> `MakerspaceMembership` queryset limited
  to members whose unit lies in the prefixes (members with no unit are hidden from a scoped actor).
* `narrow_by_unit_lookup(queryset, actor, makerspace_id, lookup, action=None)` -> any queryset, `lookup` being
  the path to the member's unit path, e.g. `"unit_choice__unit__path"` on a `MembershipRequest`.
Decision 960 (item 4): a staff member may ALSO be confined to grouping values (`apps/groupings/scope.py`). It is ANDed
with the unit scope inside `narrow_by_unit_lookup`, the one queryset seam every consumer below goes through, so no
caller filters by grouping itself; `member_in_scope`, `allowed_member_ids`, `require_request_in_scope` and
`require_space_wide` honour it too.

* `member_in_scope(actor, membership, action=None)` -> bool.
* `allowed_member_ids(actor, makerspace_id, action=None)` -> None (everyone) | set of membership ids.
* `require_member_in_scope(actor, membership, action=None)` -> raises Http404 (an out-of-scope member does not
  exist for this actor, exactly like a cross-tenant row).
* `require_request_in_scope(actor, request_row, action=None)` -> Http404 unless the join request's unit is in scope.
* `require_space_wide(actor, makerspace_id, action)` -> raises `unit_scope_forbids` (403) for space-wide
  settings. The action has no default: without one, any organization grant would lift the unit limit.
* `unit_in_scope(actor, makerspace_id, unit, action=None)` -> bool: may this actor place a member in `unit`.
"""
from django.db.models import Q
from django.http import Http404
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.accounts.platform_authority import is_platform_superadmin
from apps.makerspaces.membership_features import membership_feature_on
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.models_member_units import StaffUnitScope

MEMBER_UNIT_LOOKUP = "unit_assignment__unit__path"


def _org_confers(actor, makerspace_id, action):
    from apps.accounts.rbac_organizations import _org_actions_for
    granted = rbac.expand_implied_actions(_org_actions_for(actor, makerspace_id))
    return bool(granted) if action is None else action in granted


def unit_paths_for(actor, makerspace_id, action=None):
    """None = the whole space; otherwise the list of subtree prefixes the actor is confined to."""
    if actor is None or not getattr(actor, "is_authenticated", False):
        return None
    if is_platform_superadmin(actor):
        return None
    scopes = list(StaffUnitScope.objects.filter(
        makerspace_id=makerspace_id, membership__user=actor, membership__status="active",
    ).select_related("unit"))
    if not scopes:
        return None
    space = Makerspace.objects.filter(pk=makerspace_id).first()
    if space is None or not (membership_feature_on(space, "units") and membership_feature_on(space, "unit_scoped_staff")):
        return None
    if _org_confers(actor, makerspace_id, action):
        return None
    return sorted({row.unit.path for row in scopes if row.unit.path})


def limited_staff_count(space):
    """How many active staff a unit limit confines now: what switching the limits off would widen."""
    if not (membership_feature_on(space, "units") and membership_feature_on(space, "unit_scoped_staff")):
        return 0
    return StaffUnitScope.objects.filter(makerspace=space, membership__status="active").count()


def _prefix_q(lookup, prefixes):
    query = Q(pk__in=[])
    for prefix in prefixes:
        query |= Q(**{f"{lookup}__startswith": prefix})
    return query


def _grouping_rules(actor, makerspace_id, action=None):
    from apps.groupings import scope as grouping_scope
    return grouping_scope.rules_for(actor, makerspace_id, action)


def _is_narrowed(actor, makerspace_id, action=None):
    return unit_paths_for(actor, makerspace_id, action) is not None or _grouping_rules(
        actor, makerspace_id, action) is not None


def is_narrowed(actor, makerspace_id, action=None):
    """Is the actor confined to one unit (or grouping) of this space, for `action`?"""
    return _is_narrowed(actor, makerspace_id, action)


def limited_by_grouping(actor, makerspace_id, action=None):
    """Is the actor (also) confined to grouping values? Then what is addressed to a whole unit goes past their reach."""
    return _grouping_rules(actor, makerspace_id, action) is not None


def narrow_by_unit_lookup(queryset, actor, makerspace_id, lookup, action=None):
    prefixes = unit_paths_for(actor, makerspace_id, action)
    if prefixes is not None:
        queryset = queryset.filter(_prefix_q(lookup, prefixes))
    from apps.groupings import scope as grouping_scope
    return grouping_scope.narrow(queryset, actor, makerspace_id, lookup, action)


def narrow_memberships(queryset, actor, makerspace_id, action=None):
    return narrow_by_unit_lookup(queryset, actor, makerspace_id, MEMBER_UNIT_LOOKUP, action)


def member_in_scope(actor, membership, action=None):
    if not _is_narrowed(actor, membership.makerspace_id, action):
        return True
    return narrow_memberships(MakerspaceMembership.all_tracks.filter(pk=membership.pk), actor,
                              membership.makerspace_id, action).exists()


def require_member_in_scope(actor, membership, action=None):
    if not member_in_scope(actor, membership, action):
        raise Http404()


def unit_in_scope(actor, makerspace_id, unit, action=None):
    prefixes = unit_paths_for(actor, makerspace_id, action)
    return prefixes is None or any(unit.path.startswith(prefix) for prefix in prefixes)


def require_space_wide(actor, makerspace_id, action):
    """Refuse a space-wide setting to a unit-scoped actor (typed `unit_scope_forbids`).

    `action` is what the surface asks for: only an organization grant of that action lifts the limit.
    """
    if _is_narrowed(actor, makerspace_id, action):
        error = PermissionDenied(gettext("A unit-scoped role cannot change space-wide settings."))
        error.detail = {"code": "unit_scope_forbids", "detail": str(error.detail)}
        raise error


def holds_space_wide(actor, makerspace_id, actions):
    """Does the actor hold one of `actions` for the whole space, not only for one unit?"""
    return any(rbac.can(actor, action, makerspace_id) and not _is_narrowed(actor, makerspace_id, action)
               for action in actions)


def require_space_wide_any(actor, makerspace_id, actions):
    """`require_space_wide` for a surface that any of `actions` opens: one of them held space-wide is enough."""
    if not holds_space_wide(actor, makerspace_id, actions):
        held = next((action for action in actions if rbac.can(actor, action, makerspace_id)), actions[0])
        require_space_wide(actor, makerspace_id, held)


def request_in_scope(actor, request_row, action=None):
    """A join request is in scope through the unit its applicant chose (no unit: hidden from a scoped actor)."""
    return not _is_narrowed(actor, request_row.makerspace_id, action) or narrow_by_unit_lookup(
        type(request_row).objects.filter(pk=request_row.pk), actor,
        request_row.makerspace_id, "unit_choice__unit__path", action).exists()


def require_request_in_scope(actor, request_row, action=None):
    if not request_in_scope(actor, request_row, action):
        raise Http404()


def allowed_member_ids(actor, makerspace_id, action=None):
    """None = every member of the space; otherwise the set of community membership ids in the actor's scope."""
    if not _is_narrowed(actor, makerspace_id, action):
        return None
    return set(narrow_memberships(MakerspaceMembership.objects.filter(makerspace_id=makerspace_id), actor,
                                  makerspace_id, action).values_list("pk", flat=True))


# Decision 963 (SCOPE-FIX): the one rule for every surface that names a PERSON rather than a membership row.
def _scoped_user_subquery(actor, makerspace_id, action=None):
    return narrow_memberships(MakerspaceMembership.objects.filter(makerspace_id=makerspace_id), actor,
                              makerspace_id, action).values("user_id")


def allowed_user_ids(actor, makerspace_id, action=None):
    """None = every person; otherwise the set of user ids of the community members in the actor's scope."""
    if not _is_narrowed(actor, makerspace_id, action):
        return None
    return set(_scoped_user_subquery(actor, makerspace_id, action).values_list("user_id", flat=True))


def narrow_user_queryset(queryset, actor, makerspace_id, user_lookup, action=None):
    """Limit any queryset to rows whose `user_lookup` (e.g. "user_id", "id", "member_id") is an in-scope member.

    Unrestricted actors get the queryset back untouched. A scoped actor never sees a person with no membership
    (an account-only borrower, a guest): like a member without a unit, they belong to no scope (fail closed).
    """
    if not _is_narrowed(actor, makerspace_id, action):
        return queryset
    return queryset.filter(**{f"{user_lookup}__in": _scoped_user_subquery(actor, makerspace_id, action)})


def user_in_scope(actor, makerspace_id, user_id, action=None):
    """May this actor act on `user_id`? The boolean form of `require_user_in_scope`, for a screen's own hints."""
    try:
        require_user_in_scope(actor, makerspace_id, user_id, action)
    except Http404:
        return False
    return True


def require_user_in_scope(actor, makerspace_id, user_id, action=None):
    """Http404 unless `user_id` is a member in the actor's scope (same answer as "no such user": no oracle)."""
    if not _is_narrowed(actor, makerspace_id, action):
        return
    if not narrow_user_queryset(MakerspaceMembership.objects.filter(makerspace_id=makerspace_id, user_id=user_id),
                                actor, makerspace_id, "user_id", action).exists():
        raise Http404()
