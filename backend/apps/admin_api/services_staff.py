"""Shared, transactional staff membership attachment helpers."""

from django.utils.translation import gettext
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspace
from apps.accounts import rbac
from apps.accounts.models import User
from apps.accounts.username_allocation import allocate_username
from apps.makerspaces import limits
from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole


def _global_role_for_membership(legacy_role):
    # The GUEST_ADMIN branch is gone with the built-in role, and so is the enum member
    # itself (accounts `0009` rewrote the stored rows to `requester`, `0010` dropped the
    # choice). Removing it was safe because it gated nothing reachable: its only consumer
    # was `STAFF_ROLES`, read by `IsStaff`, whose sole `StaffAPIView` subclass overrides
    # `permission_classes`.
    if legacy_role == MakerspaceMembership.Role.SPACE_MANAGER:
        return User.Role.SPACE_MANAGER
    return User.Role.REQUESTER


def attach_staff_membership(
    *, actor, makerspace, username, first_name="", last_name="", role=None, roles=None,
):
    """Name a NEW person and make them a member, rolling back on failure.

    Decision 2255: an account that already exists joins only when its owner accepts an invitation. The
    requested username is therefore a wish, never a lookup: every account gets its own suffix, so a taken
    name answers exactly like a free one. Nobody chooses a password here: the account starts without one.
    """
    from apps.makerspaces.role_membership_writes import validated_roles

    roles = validated_roles(MakerspaceMembership(makerspace=makerspace),
                            roles if roles is not None else [role])
    role = roles[0]
    if any(item.slug != "member" for item in roles):
        raise ValidationError({"roles": gettext("Grant staff roles through the staff-roles API.")})
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write")
        from apps.makerspaces.membership_admission_settings import ensure_join_allowed
        from apps.makerspaces.platform import module_enabled
        policy = ensure_join_allowed(makerspace)
        from apps.makerspaces.membership_join_units import place_added_member, unit_for_added_member
        unit = unit_for_added_member(actor, makerspace, rbac.Action.MANAGE_MEMBERS)
        role = MakerspaceRole.objects.select_for_update().get(
            pk=role.pk, makerspace=makerspace
        )

        def create(candidate):
            user = User(username=candidate, first_name=first_name, last_name=last_name,
                        role=_global_role_for_membership(role.legacy_role))
            user.set_unusable_password()
            user.save()
            return user

        user = allocate_username(username, create=create, prefix="")
        if policy.configured and module_enabled(makerspace, "membership") and not role.granted_actions:
            from apps.makerspaces.membership_activation import _activate_membership
            membership = _activate_membership(actor, makerspace, user, role, source="staff_create")
            place_added_member(actor, membership, unit)
            return membership, True
        limits.check_quota(makerspace, "staff", adding=1)
        membership = MakerspaceMembership.objects.create(
            user=user, makerspace=makerspace, status="active", assigned_role=role,
            role=role.legacy_role or MakerspaceMembership.Role.CUSTOM,
        )
        place_added_member(actor, membership, unit)
        from apps.makerspaces.role_membership_writes import replace_membership_roles
        from apps.audit import services as audit
        changes = replace_membership_roles(
            membership=membership, roles=roles, actor=actor,
            reason="staff.roles_changed", fresh_lifecycle=True,
        )
        audit.record(actor, "staff.roles_changed", makerspace=makerspace, target=user,
                     meta={"membership_id": membership.pk,
                     "before": changes["before"], "after": changes["after"],
                     "removed_machine_type_ids": changes["removed_machine_type_ids"],
                     "removed_machine_ids": changes["removed_machine_ids"]})
        return membership, True
