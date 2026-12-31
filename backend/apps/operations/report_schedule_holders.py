"""Who may own a schedule of a report that holds names (decision 2337), and handing one over.

A personal-data window is short and never covers later runs, so a superadmin who is not staff of the space
cannot create or take over such a schedule; the space's own manager can. Reports without names run for anyone
who holds their action. A schedule whose owner no longer qualifies, left or lost the right is shown paused, its
space is told once, and a whole-space manager takes it over, confirming who keeps receiving it.
"""

from django.db import transaction
from django.utils.translation import gettext
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from apps.accounts import pii_presentation, rbac
from apps.accounts.platform_authority import is_platform_superadmin
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.makerspaces.member_unit_scope import holds_space_wide
from apps.makerspaces.models import MakerspaceMembership

#: Reports not flagged `identity_bearing` whose schedulable rows still name a person.
NAMED_REPORTS = frozenset({"cash-in-hand"})
NOT_SPACE_STAFF = "creator_not_space_staff"
LACKS_ACTION = "creator_lacks_action"


class ReportScheduleTakeOverSerializer(serializers.Serializer):
    """What the new owner confirmed. Anything not named here stops receiving the report."""

    recipient_emails = serializers.ListField(child=serializers.EmailField(max_length=254), required=False, max_length=100)
    recipient_roles = serializers.ListField(child=serializers.SlugField(max_length=80), required=False, max_length=20)
    recipient_actions = serializers.ListField(child=serializers.CharField(max_length=80), required=False, max_length=20)
    destination = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=2**63 - 1,
                                           help_text="The room to keep, or null.")


def holds_names(definition):
    return definition is None or definition.identity_bearing or definition.key in NAMED_REPORTS


def is_space_staff(user, makerspace_id):
    return MakerspaceMembership.staff_tracks.filter(makerspace_id=makerspace_id, user=user, status="active").exists()


def may_hold(user, makerspace_id, definition):
    return (not holds_names(definition) or not is_platform_superadmin(user)
            or is_space_staff(user, makerspace_id))


def require_holder(user, makerspace_id, definition):
    if not may_hold(user, makerspace_id, definition):
        raise PermissionDenied({"code": "schedule_needs_space_staff", "detail": gettext(
            "This report holds names, and a personal-data window does not cover later runs. "
            "Ask the space's own manager to set this schedule up.")})
    if holds_names(definition):  # setting it up is still opening names, staff or not
        pii_presentation.require_pii_access(user, makerspace_id)


def owner_reason(schedule, definition):
    """Why the schedule's owner stops it from running, or nothing."""
    from apps.admin_api.permissions import active_user

    creator = schedule.created_by
    if creator is None or not active_user(creator) or (
            definition is not None and not rbac.can(creator, definition.required_action, schedule.makerspace_id)):
        return LACKS_ACTION
    return "" if may_hold(creator, schedule.makerspace_id, definition) else NOT_SPACE_STAFF


def tell_managers(schedule, reason):
    """One notice in the space's staff feed each time a schedule loses its owner."""
    from apps.integrations.notification_links import local_link
    from apps.notifications.models import Notification
    from config.locale_resolution import override_for

    space = schedule.makerspace
    if reason not in (NOT_SPACE_STAFF, LACKS_ACTION):
        return
    last = AuditLog.objects.filter(
        makerspace=space, action__in=("report_schedule.paused", "report_schedule.taken_over"),
        meta__schedule_id=schedule.pk).order_by("-pk").values_list("action", flat=True).first()
    if last == "report_schedule.paused":
        return
    audit.record(None, "report_schedule.paused", makerspace=space, target=schedule,
                 meta={"schedule_id": schedule.pk, "reason": reason})
    with override_for(makerspace=space):  # a makerspace-wide row has no recipient
        why = (gettext("It holds names and its owner is not staff of this space.") if reason == NOT_SPACE_STAFF
               else gettext("Its owner can no longer run this report."))
        Notification.objects.create(
            makerspace=space, event="reports.schedule_paused", level=Notification.Level.WARNING,
            title=gettext("A scheduled report is paused"),
            body=f"{why} {gettext('A space manager can take it over on the Reports page.')}",
            url_path=local_link(space, "admin", "reports")[:300])


def dropped_addresses(schedule):
    """Addresses that never pass to a new owner: the old owner's own, and a superadmin's who is not staff."""
    from django.db.models.functions import Lower

    from apps.accounts.models import User

    listed = {email.strip().casefold() for email in schedule.recipient_emails or []}
    if not listed:
        return set()
    previous = schedule.created_by
    dropped = listed & {(previous.email or "").strip().casefold()} if previous is not None else set()
    for user in User.objects.annotate(address=Lower("email")).filter(address__in=listed):
        if is_platform_superadmin(user) and not is_space_staff(user, schedule.makerspace_id):
            dropped.add(user.address)
    return dropped


def _user_ids(addresses):
    """The accounts behind these addresses; an outside address has none and is only counted."""
    from django.db.models.functions import Lower

    from apps.accounts.models import User

    listed = {email.strip().casefold() for email in addresses}
    if not listed:
        return []
    return sorted(user.pk for user in User.objects.annotate(address=Lower("email")).filter(address__in=listed))


def take_over(schedule, actor, confirmed):
    """The manager becomes the owner, and only the recipients they confirmed stay."""
    forced = dropped_addresses(schedule)
    wanted = {email.strip().casefold() for email in confirmed.get("recipient_emails", [])} - forced
    room = schedule.destination
    before = {"email": list(schedule.recipient_emails or []), "role": list(schedule.recipient_roles or []),
              "action": list(schedule.recipient_actions or [])}
    after = {"email": [value for value in before["email"] if value.strip().casefold() in wanted],
             "role": [value for value in before["role"] if value in confirmed.get("recipient_roles", [])],
             "action": [value for value in before["action"] if value in confirmed.get("recipient_actions", [])]}
    keep_room = room is not None and confirmed.get("destination") == room.pk
    gone = {kind: [value for value in values if value not in after[kind]] for kind, values in before.items()}
    room_ids = [] if room is None else [room.pk]
    with transaction.atomic():
        schedule.created_by = actor
        schedule.recipient_emails, schedule.recipient_roles = after["email"], after["role"]
        schedule.recipient_actions = after["action"]
        if not keep_room:
            schedule.destination = None
        schedule.is_active = bool(keep_room or any(after.values()))  # nobody left: it waits for an edit
        schedule.save(update_fields=["created_by", "recipient_emails", "recipient_roles", "recipient_actions",
                                     "destination", "is_active", "updated_at"])
        audit.record(actor, "report_schedule.taken_over", makerspace=schedule.makerspace, target=schedule,
                     meta={"schedule_id": schedule.pk, "report_key": schedule.report_key,
                           # The log is append-only: ids and counts only, never an address or a room's label.
                           "kept_count": sum(map(len, after.values())) + int(keep_room),
                           "dropped_count": sum(map(len, gone.values())) + int(not keep_room) * len(room_ids),
                           "kept_user_ids": _user_ids(after["email"]), "dropped_user_ids": _user_ids(gone["email"]),
                           "kept_roles": after["role"], "dropped_roles": gone["role"],
                           "kept_actions": after["action"], "dropped_actions": gone["action"],
                           "kept_destination_ids": room_ids if keep_room else [],
                           "dropped_destination_ids": [] if keep_room else room_ids})
        dropped = sum(map(len, gone.values())) + int(not keep_room) * len(room_ids)
        if dropped:
            transaction.on_commit(lambda: _tell_dropped(schedule, dropped), robust=True)


def _tell_dropped(schedule, dropped):
    """One staff-feed notice, so the space (its former owner included) sees that a report stopped reaching some."""
    from apps.integrations.notification_links import local_link
    from apps.notifications.models import Notification
    from config.locale_resolution import override_for

    space = schedule.makerspace
    with override_for(makerspace=space):
        Notification.objects.create(
            makerspace=space, event="reports.recipients_dropped", level=Notification.Level.INFO,
            title=gettext("A scheduled report has a new owner"),
            body=gettext("Recipients removed when it was taken over: %(count)s. Check it on the Reports page.")
            % {"count": dropped},
            url_path=local_link(space, "admin", "reports")[:300])


def may_take_over(user, schedule, definition):
    return (holds_space_wide(user, schedule.makerspace_id, (rbac.Action.MANAGE_MAKERSPACE,))
            and rbac.can(user, definition.required_action, schedule.makerspace_id)
            and may_hold(user, schedule.makerspace_id, definition))
