from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts import rbac
from apps.accounts.models import User
from apps.integrations.notification_api_access import require_positive_makerspace_id
from apps.machines import role_scope
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.platform import feature_enabled
from apps.makerspaces.servability import servable_queryset
from apps.notifications.models_inbox import NotificationInboxRow


def legacy_staff_feed_space(user, makerspace_id):
    makerspace = get_object_or_404(
        rbac.scope_by_makerspace(
            user,
            servable_queryset(),
            makerspace_field="id",
        ),
        pk=makerspace_id,
    )
    require_module(makerspace, "notifications")
    if rbac.is_handout_only(user, makerspace.id):
        raise PermissionDenied()
    # A `Notification` carries no machine provenance, and `read_at` is makerspace-wide, so
    # one team's acknowledgement would silence the row for every other team. Rather than
    # give a per-type maintainer a feed they cannot be scoped to, the inbox is withheld
    # from them entirely -- an accepted cost: they rely on email/chat, where per-event
    # recipient rules already narrow by machine. Adding provenance and a per-recipient
    # read state is the alternative, and it is a larger change than this phase.
    if role_scope.is_machine_only(user, makerspace.id):
        raise PermissionDenied()
    if not (
        rbac.can(user, rbac.Action.VIEW_INVENTORY, makerspace.id)
        or rbac.can(user, rbac.Action.MANAGE_PRINTING, makerspace.id)
        or rbac.can(user, rbac.Action.MANAGE_MAKERSPACE, makerspace.id)
    ):
        raise PermissionDenied()
    return makerspace


def require_shared_read_mark(user, makerspace_id):
    """`Notification.read_at` is one mark for all staff, so a reader limited to one unit may not set it (2304)."""
    from apps.makerspaces.member_unit_scope import require_space_wide_any

    require_space_wide_any(user, makerspace_id, (
        rbac.Action.VIEW_INVENTORY, rbac.Action.MANAGE_PRINTING, rbac.Action.MANAGE_MAKERSPACE))


def personal_space(user, makerspace_id, *, preferences=False):
    if not (user.is_active and user.access_status == User.AccessStatus.ACTIVE and not user.is_tenant_dump_stub):
        raise PermissionDenied()
    require_positive_makerspace_id(makerspace_id)
    if rbac.personal_notification_membership_refused(user, makerspace_id):
        raise PermissionDenied()
    space = get_object_or_404(rbac.scope_notification_policy(
        servable_queryset(), makerspace_id=makerspace_id, field="pk",
    ))
    membership = rbac.scope_by_makerspace(user, MakerspaceMembership.objects.all()).filter(
        makerspace=space, user=user, status="active",
    ).first()
    # A debt/loan owner without membership can reach rows written specifically to them.
    owned = rbac.scope_personal_notifications(user, NotificationInboxRow.objects.all()).filter(
        makerspace=space,
    ).exists()
    if membership is None and not owned and not rbac.effective_actions(user, space.pk):
        raise NotFound()  # Identical to a missing id after the exception handler (decision 1236).
    require_module(space, "notifications")
    key = "notifications.member_preferences" if preferences else "notifications.member_inbox"
    # Staff can always reach their personal inbox. Member feature gates stay opt-in.
    if (preferences or not rbac.effective_actions(user, space.pk)) and not feature_enabled(space, key):
        from apps.makerspaces.guards import feature_off
        raise feature_off(key)
    return space
