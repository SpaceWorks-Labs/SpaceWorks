"""Locked revalidation for staff actions that mint authority for another person."""

from dataclasses import dataclass

from django.db import connection
from rest_framework.exceptions import PermissionDenied

from apps.core.lock_order import lock_makerspace_rows
from apps.accounts import rbac
from apps.accounts.rbac_roles import additional_roles_prefetch
from apps.accounts.models import User
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MakerspaceRole
from apps.makerspaces.servability import is_servable


@dataclass(frozen=True)
class LockedStaffAuthority:
    makerspace: Makerspace
    actor: User
    membership: MakerspaceMembership | None
    role: MakerspaceRole | None


def lock_and_validate_staff_authority(
    *, actor, makerspace_id: int, allowed_actions: frozenset[str]
) -> LockedStaffAuthority:
    """Lock authority in makerspace → user → membership → role order and revalidate it.

    This helper is shared with the witnessed-waiver work at integration. Keep its
    signature and lock order aligned there rather than copying either authorization rule.
    The caller must already be inside ``transaction.atomic()``.
    """
    if not connection.in_atomic_block:
        raise RuntimeError("Staff authority must be validated inside transaction.atomic().")

    makerspace = lock_makerspace_rows((makerspace_id,), role="write").first()
    if makerspace is None:
        raise PermissionDenied()
    locked_actor = User.objects.select_for_update().filter(pk=actor.pk).first()
    if locked_actor is None:
        raise PermissionDenied()
    if (
        not locked_actor.is_active
        or locked_actor.access_status != User.AccessStatus.ACTIVE
        or locked_actor.must_change_password
        or not is_servable(makerspace)
    ):
        raise PermissionDenied()

    membership = (
        MakerspaceMembership.staff_tracks.prefetch_related(additional_roles_prefetch()).select_for_update()
        .filter(user=locked_actor, makerspace=makerspace, status="active")
        .first()
    )
    role = None
    if membership is not None and membership.assigned_role_id is not None:
        role = MakerspaceRole.objects.select_for_update().get(
            pk=membership.assigned_role_id
        )
        membership.assigned_role = role

    is_global_superadmin = bool(
        locked_actor.is_superuser or locked_actor.role == User.Role.SUPERADMIN
    )
    if is_global_superadmin:
        effective_actions = set(rbac.ROLE_GRANTABLE_ACTIONS)
    else:
        effective_actions = rbac.actions_for_membership(membership)
    if not effective_actions.intersection(allowed_actions):
        raise PermissionDenied()
    # The request actor's own `can()` answers too: it also honours session/device authority limits the
    # locked membership read above cannot see, and it is the check the D07 role census records. Only ever
    # narrows what the locked read admitted.
    if not any(rbac.can(actor, action, makerspace.pk) for action in allowed_actions):
        raise PermissionDenied()

    return LockedStaffAuthority(makerspace, locked_actor, membership, role)
