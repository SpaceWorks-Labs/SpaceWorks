"""Tenant-bound candidate discovery, with live authority and consent checks."""
from django.db.models import Q
from apps.accounts import rbac
from apps.accounts.models import User
from apps.makerspaces.models import MakerspaceMembership
from apps.organizations.models import OrganizationMembership
from apps.integrations.recipients_owners import eligible_owner


def authorized(user, space, event=None):
    if not eligible_owner(space, user.pk) or user.must_change_password:
        return False
    local = rbac.scope_notification_policy(MakerspaceMembership.staff_tracks.all(), makerspace_id=space.pk)
    if local.filter(user=user).exclude(status="active", receives_notifications=True).exists():
        return False
    if rbac.can(user, rbac.Action.VIEW_FINANCE, space.pk):
        return True
    if event is not None:
        from apps.events.event_authority import can
        return can(user, event, "review_reimbursements")
    return False


def reviewers(programme, event_key):
    from apps.events.models import EventStaffGrant
    from apps.integrations.recipients import has_selection, selected_user_ids
    event, space = programme.event, programme.event.makerspace
    local = rbac.scope_notification_policy(MakerspaceMembership.staff_tracks.all(), makerspace_id=space.pk)
    ids = set(local.filter(status="active", receives_notifications=True).values_list("user_id", flat=True))
    organizations = rbac.scope_notification_policy(OrganizationMembership.objects.all(),
        makerspace_id=space.pk, field="organization__makerspace_links__makerspace_id")
    ids.update(organizations.filter(status="active").values_list("user_id", flat=True))
    grants = rbac.scope_notification_policy(EventStaffGrant.objects.all(), makerspace_id=space.pk)
    ids.update(grants.filter(Q(event=event) | Q(series_id=event.series_id, series__isnull=False))
               .values_list("user_id", flat=True))
    ids.update(OrganizationMembership.objects.filter(Q(organization__organized_events__event=event)
        | Q(organization__organized_event_series__series_id=event.series_id,
            organization__organized_event_series__series__isnull=False))
               .values_list("user_id", flat=True))
    if programme.approved_by_id:
        ids.add(programme.approved_by_id)
    if has_selection(space, "events", event_key):
        ids.intersection_update(selected_user_ids(space, "events", event_key))
    return [user for user in User.objects.filter(pk__in=ids).order_by("pk") if authorized(user, space, event)]
