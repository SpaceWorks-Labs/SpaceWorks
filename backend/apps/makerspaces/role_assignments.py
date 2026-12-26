"""Locked role assignment and community-only roster delegation."""

from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.lock_order import lock_makerspace
from apps.accounts import rbac
from apps.accounts.rbac_roles import additional_roles_prefetch, membership_roles
from apps.audit import services as audit
from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
from apps.accounts.constants import SPACE_MANAGER_ROLE


def can_assign_roles(actor, makerspace, roles, target_membership=None):
    """Revalidate the actor ceiling against the complete union under locks."""
    from apps.makerspaces.role_authority import _locked_actor_actions, _superadmin
    from apps.makerspaces.role_membership_writes import validated_roles

    roles = list(roles)
    if (any(role.makerspace_id != makerspace.pk for role in roles)
            or (target_membership and target_membership.makerspace_id != makerspace.pk)):
        raise PermissionDenied()
    roles = validated_roles(
        target_membership or MakerspaceMembership(makerspace=makerspace), roles
    )
    if any(role.slug != "member" for role in roles) or (
            target_membership and target_membership.track == MakerspaceMembership.Track.STAFF):
        from apps.accounts.staff_account_policy import require_authority

        require_authority(actor, makerspace,
                          target=target_membership.user if target_membership else None, roles=roles)
        return True
    actions = set().union(*(set(role.granted_actions) for role in roles))
    actor_actions = _locked_actor_actions(actor, makerspace)
    if rbac.Action.MANAGE_MAKERSPACE not in actor_actions:
        if (rbac.Action.MANAGE_MEMBERS not in actor_actions
                or [role.slug for role in roles] != ["member"]
                or (target_membership and rbac.actions_for_membership(target_membership))):
            raise PermissionDenied()
        return True
    if _superadmin(actor):
        return True
    if target_membership and rbac.Action.MANAGE_MAKERSPACE in rbac.actions_for_membership(target_membership):
        raise PermissionDenied()
    if rbac.Action.MANAGE_MAKERSPACE in actions or not actions <= (
        actor_actions - {rbac.Action.MANAGE_MAKERSPACE}
    ):
        raise PermissionDenied()
    return True


def can_assign_role(actor, makerspace, role, target_membership=None):
    return can_assign_roles(actor, makerspace, [role], target_membership)


def set_membership_roles(*, makerspace, actor, membership, roles, audit_membership_change=False):
    """Replace the complete role set, preserving the existing assignment lock order."""
    from apps.makerspaces.role_membership_writes import replace_membership_roles, validated_roles

    roles = list(roles)
    if membership.makerspace_id != makerspace.pk or any(
        role.makerspace_id != makerspace.pk for role in roles
    ):
        raise PermissionDenied()
    with transaction.atomic():
        from apps.core.lock_order import enter_pii_fence
        from apps.tenant_migration.gate_runtime import assert_write_allowed

        assert_write_allowed(makerspace.pk)
        if membership.track == MakerspaceMembership.Track.STAFF:
            enter_pii_fence((makerspace.pk,))
        makerspace = lock_makerspace(makerspace.pk, role="write", no_key=True)  # the strength staff_write callers hold
        from apps.accounts.models import User
        actor = User.objects.get(pk=actor.pk)
        # Keep the pre-existing primary-role lock in its original position.
        # Additional roles are immutable and need no new row locks.
        requested_ids = {role.pk for role in roles}
        current_roles = list(MakerspaceRole.objects.filter(
            pk__in=requested_ids, makerspace=makerspace,
        ))
        if len(current_roles) != len(requested_ids):
            raise PermissionDenied()
        roles = validated_roles(membership, current_roles)
        primary = MakerspaceRole.objects.select_for_update().get(pk=roles[0].pk)
        roles[0] = primary
        membership = (
            MakerspaceMembership.track_manager(membership.track).select_for_update()
            .prefetch_related(additional_roles_prefetch())
            .get(pk=membership.pk, makerspace=makerspace)
        )
        if membership.status != "active":
            raise ValidationError({"code": "membership_inactive",
                                   "detail": gettext("Only active memberships can change role.")})
        can_assign_roles(actor, makerspace, roles, target_membership=membership)
        if [role.pk for role in membership_roles(membership)] == [role.pk for role in roles]:
            return membership
        if (membership.track == MakerspaceMembership.Track.STAFF
                and SPACE_MANAGER_ROLE not in {role.slug for role in roles}):
            from apps.accounts.staff_account_policy import protect_last_manager

            protect_last_manager(makerspace, membership)
        changes = replace_membership_roles(
            membership=membership, roles=roles, actor=actor, reason="staff.roles_changed",
        )
        audit.record(actor, "staff.roles_changed", makerspace=makerspace,
                     target=membership.user, meta={"membership_id": membership.pk,
                     "before": changes["before"], "after": changes["after"],
                     "removed_machine_type_ids": changes["removed_machine_type_ids"],
                     "removed_machine_ids": changes["removed_machine_ids"]})
        if audit_membership_change:
            audit.record(actor, "membership.role_changed", makerspace=makerspace, target=membership,
                         meta={"role_ids": [role.pk for role in roles]})
        return membership


def assign_role(*, makerspace, actor, membership, role):
    return set_membership_roles(
        makerspace=makerspace, actor=actor, membership=membership, roles=[role],
    )
