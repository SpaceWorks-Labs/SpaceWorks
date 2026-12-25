"""Who may own a schedule of a report that holds names (decision 2337).

A personal-data window is short and never covers later runs, so a superadmin who is not staff of the space
cannot create or take over such a schedule; the space's own manager can. Reports without names run for anyone
who holds their action. An existing schedule that no longer qualifies is shown paused, its space is told once,
and a manager takes it over.
"""

from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.accounts.platform_authority import is_platform_superadmin
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership

#: Reports not flagged `identity_bearing` whose schedulable rows still name a person.
NAMED_REPORTS = frozenset({"cash-in-hand"})
NOT_SPACE_STAFF = "creator_not_space_staff"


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


def paused_reason(schedule, definition):
    creator = schedule.created_by
    return "" if creator is None or may_hold(creator, schedule.makerspace_id, definition) else NOT_SPACE_STAFF


def tell_managers(schedule, reason):
    """One notice in the space's staff feed, the first time a schedule is found paused for its owner."""
    from apps.integrations.notification_links import local_link
    from apps.notifications.models import Notification
    from config.locale_resolution import override_for

    space = schedule.makerspace
    if reason != NOT_SPACE_STAFF or AuditLog.objects.filter(
            makerspace=space, action="report_schedule.paused", meta__schedule_id=schedule.pk).exists():
        return
    audit.record(None, "report_schedule.paused", makerspace=space, target=schedule,
                 meta={"schedule_id": schedule.pk, "reason": reason})
    with override_for(makerspace=space):  # a makerspace-wide row has no recipient
        Notification.objects.create(
            makerspace=space, event="reports.schedule_paused", level=Notification.Level.WARNING,
            title=gettext("A scheduled report is paused"),
            body=gettext("It holds names and its owner is not staff of this space. A space manager can take it "
                         "over on the Reports page."),
            url_path=local_link(space, "admin", "reports")[:300])


def take_over(schedule, actor):
    """The manager becomes the owner: later runs use their reach."""
    with transaction.atomic():
        schedule.created_by = actor
        schedule.save(update_fields=["created_by", "updated_at"])
        audit.record(actor, "report_schedule.taken_over", makerspace=schedule.makerspace, target=schedule,
                     meta={"schedule_id": schedule.pk, "report_key": schedule.report_key})


def may_take_over(user, schedule, definition):
    return (rbac.can(user, rbac.Action.MANAGE_MAKERSPACE, schedule.makerspace_id)
            and may_hold(user, schedule.makerspace_id, definition))
