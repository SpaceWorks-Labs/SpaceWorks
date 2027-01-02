"""Decision 960 (item 4): staff scope by grouping value.

Like unit scope (`makerspaces/member_unit_scope.py`, which calls into this module from its single narrowing
function), a grouping scope is NOT an RBAC action: it never grants anything, it only removes members from what a
`MakerspaceMembership`-derived staff role could already see. It is applied AFTER `rbac.scope_by_action`, which stays
the tenancy boundary, and it is ANDed with the unit scope.

A staff membership holds any number of `StaffGroupingScope` rows. Rows in the SAME dimension are ORed (any of these
regions); different dimensions are ANDed (this region AND this skill level). A value covers itself and every value
beneath it in a tree. A member with no value in a scoped dimension is hidden from the scoped actor.

Who is never narrowed (`rules_for` returns None): a superadmin; an actor whose authority for the action comes from an
ORGANIZATION grant; staff with no `StaffGroupingScope` row; any space with `membership.groupings` or
`membership.grouping_scoped_staff` off.

`narrow(queryset, actor, makerspace_id, lookup, action)` is the only queryset seam. `lookup` is the same unit-path
lookup the caller already hands the unit scope; it is translated to the member (or join request) key it hangs off.
A lookup this module cannot translate FAILS CLOSED for a scoped actor (an empty queryset), never open.
"""
from django.db.models import Exists, OuterRef, Q

from apps.accounts.platform_authority import is_platform_superadmin
from apps.groupings.models import MembershipGroupingValue, RequestGroupingValue, StaffGroupingScope

# unit-path lookup -> (row kind, key of the member / request the row hangs off)
_LOOKUPS = {
    "unit_assignment__unit__path": ("member", "pk"),
    "membership__unit_assignment__unit__path": ("member", "membership_id"),
    "unit_choice__unit__path": ("request", "pk"),
}


def rules_for(actor, makerspace_id, action=None):
    """None = not narrowed; otherwise {dimension_id: [path prefixes]} the actor is confined to."""
    if actor is None or not getattr(actor, "is_authenticated", False):
        return None
    if is_platform_superadmin(actor):
        return None
    rows = list(StaffGroupingScope.objects.filter(
        makerspace_id=makerspace_id, membership__user=actor, membership__status="active",
    ).select_related("value"))  # a row stays enforcing even when its value is archived (fail closed)
    if not rows:
        return None
    from apps.makerspaces.member_unit_scope import _org_confers
    from apps.makerspaces.membership_features import membership_feature_on
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.filter(pk=makerspace_id).first()
    if space is None or not (membership_feature_on(space, "groupings")
                             and membership_feature_on(space, "grouping_scoped_staff")):
        return None
    # `action=None` never lifts the scope: an unrelated organization grant must not widen it. Callers pass the concrete action.
    if action is not None and _org_confers(actor, makerspace_id, action):
        return None
    rules = {}
    for row in rows:
        # A blank path would make `startswith` match every value of the dimension: it contributes NOTHING instead.
        rules.setdefault(row.value.dimension_id, set())
        if row.value.path:
            rules[row.value.dimension_id].add(row.value.path)
    return {dimension: sorted(paths) for dimension, paths in rules.items()}


def _held(model, owner_field, key, dimension_id, prefixes):
    """Exists(): the member / request holds a value in `dimension_id` under one of the prefixes."""
    query = Q(pk__in=[])  # no usable prefix = matches nothing, never everything
    for prefix in prefixes:
        if prefix:
            query |= Q(value__path__startswith=prefix)
    return Exists(model.objects.filter(query, dimension_id=dimension_id, **{owner_field: OuterRef(key)}))


def narrow(queryset, actor, makerspace_id, lookup, action=None):
    rules = rules_for(actor, makerspace_id, action)
    if rules is None:
        return queryset
    kind = _LOOKUPS.get(lookup)
    if kind is None:
        return queryset.none()
    model, owner_field = (MembershipGroupingValue, "membership_id") if kind[0] == "member" else (
        RequestGroupingValue, "request_id")
    for dimension_id, prefixes in rules.items():
        queryset = queryset.filter(_held(model, owner_field, kind[1], dimension_id, prefixes))
    return queryset


def value_in_scope(actor, makerspace_id, value, action=None):
    """May this actor place a member in `value`? (A scoped actor only hands out values inside their own scope.)"""
    rules = rules_for(actor, makerspace_id, action)
    if rules is None or value.dimension_id not in rules:
        return True
    return bool(value.path) and any(prefix and value.path.startswith(prefix) for prefix in rules[value.dimension_id])
