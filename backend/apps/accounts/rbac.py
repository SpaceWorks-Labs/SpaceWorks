"""Single source of truth for role permissions + makerspace scoping (PRD §4).

The implementation is split by dependency layer; this module keeps the public import
surface stable and owns the path-pinned tenant-servability delegation bodies.
"""

from django.db.models import F

from apps.accounts.models import User
from apps.accounts.rbac_bookings import scope_personal_bookings

from .rbac_actions import (
    ALL,
    ALL_ACTIONS,
    HANDOUT_ACTIONS,
    IMPLIED_ACTIONS,
    ORGANIZATION_GRANTABLE_ACTIONS,
    ROLE_FORBIDDEN_ACTIONS,
    ROLE_GRANTABLE_ACTIONS,
    ROLE_SUPERADMIN_ASSIGNABLE_ACTIONS,
    Action,
    _HANDOUT_MUTATIONS,
    _MEMBERSHIP_ROLE_ACTIONS,
    _action_scope_filters,
    actions_for_membership,
    actions_for_organization_membership,
    actions_satisfying,
    expand_implied_actions,
)
from .rbac_memberships import (
    _membership_for,
    _membership_is_space_manager,
    _scope_ids,
    _staff_rows,
    membership_role,
)
from .rbac_borrowers import scope_by_borrower
from .rbac_catalogue import scope_public_catalogue, scope_verified_tenant
from .rbac_organizations import (
    _org_actions_for,
    _organization_authority_memberships,
    _org_scope_for_action,
    has_any_org_authority,
)
from .rbac_superadmin import _id_in, _is_superadmin
from .rbac_notifications import (
    personal_notification_membership_refused, scope_notification_policy, scope_personal_notifications,
)


def resolve_scope(actor):
    """Return the set of makerspace ids the actor may act in, or ALL."""
    if _actor_refused(actor):
        return set()
    if actor.is_superuser or actor.role == User.Role.SUPERADMIN:
        return _superadmin_visible_ids()
    # Organization grants confer actions, not identity, so they never widen this
    # action-agnostic scope (or scope_by_makerspace(), which derives from it). Both
    # tracks count: a person sees the spaces they belong to and the ones they staff.
    return _exclude_archived_ids(_scope_ids(actor))


def scope_by_makerspace(actor, queryset, makerspace_field="makerspace_id"):
    """Filter a makerspace-owned queryset to the actor's scope (superadmin: unchanged)."""
    scope = resolve_scope(actor)
    if scope is ALL:
        return queryset
    if not scope:
        return queryset.none()
    return queryset.filter(**{f"{makerspace_field}__in": scope})


def scope_for_scheduled_work(queryset, *, makerspace_id=None, field="makerspace_id"):
    """Scope internal scheduler work without impersonating a staff User.

    Background work excludes archived and inactive tenants. Keep
    not-restored/frozen tenants in the scan so the write gate can count skips.
    This is an internal query boundary, never authorization for an HTTP actor;
    callers must still hold the tenant write gate before modifying scoped rows.
    """
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.servability import archived_or_inactive_makerspace_ids

    tenants = Makerspace.objects.exclude(pk__in=archived_or_inactive_makerspace_ids())
    if makerspace_id is not None:
        if type(makerspace_id) is not int or makerspace_id < 1:
            raise ValueError("Scheduled work requires a persisted makerspace id.")
        tenants = tenants.filter(pk=makerspace_id)
    return queryset.filter(**{f"{field}__in": tenants.values("pk")})


def makerspaces_for_action(actor, action):
    """Return makerspace ids where actor's membership role grants action, or ALL."""
    if _actor_refused(actor):
        return set()
    if actor.is_superuser or actor.role == User.Role.SUPERADMIN:
        return _superadmin_visible_ids()
    if action in ROLE_FORBIDDEN_ACTIONS:
        return set()
    assigned_filter, legacy_roles = _action_scope_filters(action)
    assigned_scope = set(
        _staff_rows(actor).filter(
            status="active",
            assigned_role__isnull=False,
            assigned_role__makerspace=F("makerspace"),
        ).filter(assigned_filter).values_list("makerspace_id", flat=True)
    )
    legacy_scope = (
        set(
            _staff_rows(actor).filter(
                status="active",
                assigned_role__isnull=True,
                role__in=legacy_roles,
            ).values_list("makerspace_id", flat=True)
        )
        if legacy_roles
        else set()
    )
    org_scope = _org_scope_for_action(actor, action)
    return _exclude_archived_ids(assigned_scope | legacy_scope | org_scope)


def makerspaces_for_actions(actor, *actions):
    """Union of makerspace scopes across several actions, or ALL.

    A makerspace is included if the actor's membership role grants ANY of the
    given actions there. Used where one console surface is reachable by more
    than one role (e.g. the staff makerspace switcher: VIEW_INVENTORY staff OR
    print managers with only MANAGE_PRINTING)."""
    combined = set()
    for action in actions:
        scope = makerspaces_for_action(actor, action)
        if scope is ALL:
            return ALL
        combined |= scope
    return combined


def scope_by_action(actor, action, queryset, field="makerspace_id"):
    """Filter queryset to makerspaces where actor's membership grants action."""
    scope = makerspaces_for_action(actor, action)
    if scope is ALL:
        return queryset
    if not scope:
        return queryset.none()
    return queryset.filter(**{f"{field}__in": scope})


def scope_by_action_or_local_staff(actor, action, queryset, field="makerspace_id"):
    """Resolve rows for an explicit action check, including local staff (593).

    Callers MUST check the required action before validation, writes or disclosure.
    This only adds staff visibility for a precise 403; community, device and client
    principals keep action-only scope. Native/claim authority limits still apply.
    """
    authorized = scope_by_action(actor, action, queryset, field=field)
    if not isinstance(actor, User) or _actor_refused(actor) or _is_superadmin(actor):
        return authorized
    from .session_authority import staff_authority_limit
    from .staff_identity import staff_makerspace_ids

    local = resolve_scope(actor) & staff_makerspace_ids(actor)
    limit = staff_authority_limit(actor)
    if limit is not None:
        local &= limit
    if not local:
        return authorized
    return authorized | queryset.filter(**{f"{field}__in": local})


def scope_by_visibility_or_action(actor, action, queryset, field="makerspace_id"):
    """Admit rows the actor can SEE, leaving 403-vs-404 to the permission check.

    Visible means local membership scope UNION the action's scope (including org
    grants). The handler still calls ``can`` afterwards and returns 403 from there.
    """
    scope = resolve_scope(actor)
    if scope is ALL:
        return queryset
    action_scope = makerspaces_for_action(actor, action)
    if action_scope is ALL:
        return queryset
    visible = scope | action_scope
    if not visible:
        return queryset.none()
    return queryset.filter(**{f"{field}__in": visible})


def effective_actions(actor, makerspace_id) -> set:
    """Return the membership-effective actions for an actor in one makerspace."""
    if _actor_refused(actor):
        return set()
    if _id_in(makerspace_id, archived_makerspace_ids()):
        return set()
    if actor.is_superuser or actor.role == User.Role.SUPERADMIN:
        return set(ROLE_GRANTABLE_ACTIONS)
    return actions_for_membership(
        _membership_for(actor, makerspace_id)
    ) | _org_actions_for(actor, makerspace_id)


def is_space_manager_identity(actor, makerspace_id) -> bool:
    """Return whether actor has the space-manager identity in this makerspace.

    This deliberately does not infer identity from actions: Machine Managers and
    custom roles granted manage_machines cannot configure types or pricing.
    """
    if _actor_refused(actor):
        return False
    if _id_in(makerspace_id, archived_makerspace_ids()):
        return False
    if actor.is_superuser or actor.role == User.Role.SUPERADMIN:
        return True
    membership = _membership_for(actor, makerspace_id)
    return bool(membership and _membership_is_space_manager(membership))


def is_handout_only(actor, makerspace_id) -> bool:
    """Whether the actor has a handover-only action bundle in one makerspace."""
    actions = effective_actions(actor, makerspace_id)
    return bool(actions) and actions <= HANDOUT_ACTIONS and bool(
        actions & _HANDOUT_MUTATIONS
    )


def can(actor, action, makerspace_id=None):
    """True if `actor` may perform `action` within `makerspace_id`.

    Superadmin: everything. Everyone else: authority is per-makerspace, so a
    makerspace_id is required and the membership role decides the allowed actions."""
    if _actor_refused(actor) or not actor.is_active or actor.access_status == User.AccessStatus.SUSPENDED:
        return False
    if makerspace_id is not None and _id_in(makerspace_id, archived_makerspace_ids()):
        return False
    if actor.is_superuser or actor.role == User.Role.SUPERADMIN:
        return True
    if makerspace_id is None:
        return False
    if action in actions_for_membership(_membership_for(actor, makerspace_id)):
        return True
    return action in _org_actions_for(actor, makerspace_id)


def archived_makerspace_ids():
    """Compatibility name for every makerspace normal RBAC must exclude."""
    from apps.makerspaces.servability import unservable_makerspace_ids

    return unservable_makerspace_ids()


def _actor_refused(actor):
    """Tenant-dump stubs never become principals through later field edits."""
    return bool(
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or getattr(actor, "is_tenant_dump_stub", False)
    )


def _exclude_archived_ids(scope):
    archived = archived_makerspace_ids()
    return scope - archived if archived else scope


def _superadmin_visible_ids():
    """Every servable makerspace id for a global superadmin, or ALL when none is archived."""
    excluded = archived_makerspace_ids()
    if not excluded:
        return ALL
    from apps.makerspaces.models import Makerspace

    return set(Makerspace.objects.exclude(id__in=excluded).values_list("id", flat=True))
