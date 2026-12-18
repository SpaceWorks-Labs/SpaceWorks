"""In-app notice when a platform-credential or space quota is FIRST reached in a month (decision 281).

Once per (space, key, month): the caller (`platform_limits.note_reached`) only calls this after it has
proven no ``platform_credential_limit.reached`` audit row exists for that period, and the inbox rows
use a deterministic ``event_key`` so a retry can never double-post. Recipients: the space's Space
Managers (staff memberships holding MANAGE_MAKERSPACE) and every superadmin. Fail-safe: a notice never
breaks delivery. Staff-feed reach is by area (`legacy_feed_scope`): this event is an unplaced key, so
only a Space Manager or superadmin sees it.
"""
import logging
from uuid import NAMESPACE_URL, uuid5

from django.utils.translation import gettext

from apps.core.lock_order import lock_makerspaces

logger = logging.getLogger(__name__)
EVENT = "platform_limit.reached"
USAGE_LINK = "/admin/usage"


def _link_for(space, user):
    from apps.accounts.models import User
    if user.is_superuser or user.role == User.Role.SUPERADMIN:
        return "/admin/platform-spaces"
    return USAGE_LINK


def recipients(space):
    from apps.accounts import rbac
    from apps.accounts.models import User
    from apps.makerspaces.models import MakerspaceMembership
    managers = [m.user for m in rbac.scope_notification_policy(
        MakerspaceMembership.staff_tracks.all(), makerspace_id=space.pk).filter(
        status="active", user__is_active=True,
        user__is_tenant_dump_stub=False, user__retired_at__isnull=True, user__merged_into__isnull=True,
        user__access_status=User.AccessStatus.ACTIVE).select_related("user")
        if rbac.can(m.user, rbac.Action.MANAGE_MAKERSPACE, space.pk)]
    from django.db.models import Q
    from apps.accounts.platform_authority import is_platform_superadmin
    admins = list(User.objects.filter(Q(is_superuser=True) | Q(role=User.Role.SUPERADMIN),
        is_active=True, access_status=User.AccessStatus.ACTIVE, is_tenant_dump_stub=False,
        retired_at__isnull=True, merged_into__isnull=True))
    seen, out = set(), []
    for user in managers + [admin for admin in admins if is_platform_superadmin(admin)]:
        if user.pk not in seen:
            seen.add(user.pk)
            out.append(user)
    return out


def _summary(space, event, title, summary, key, period, threshold):
    from apps.integrations.operational_notice_settings import render_governance
    from apps.accounts import rbac
    from apps.integrations.models_email import EmailTemplate
    if rbac.scope_notification_policy(EmailTemplate.objects.all(), makerspace_id=space.pk).filter(
            stream="accounts", audience="staff", key="quota_warning", is_active=True).exists():
        from types import SimpleNamespace
        from apps.integrations.operation_failure_notifications import render
        return render(SimpleNamespace(makerspace=space, recipient=None, event="quota_warning",
            context={"threshold": threshold, "quota_key": key, "period": str(period)}))
    return render_governance(event, subject=title, body=summary, makerspace_name=space.name,
        threshold=threshold, quota_key=key, period=str(period))


def _enabled(space, user, event):
    from apps.accounts.platform_authority import is_platform_superadmin
    from apps.integrations.operational_notice_settings import summary_recipient
    if not is_platform_superadmin(user) and not summary_recipient(space.pk, user.pk):
        return False
    from apps.integrations.notification_personal_policy import personal_enabled
    from apps.integrations.notification_catalog import is_notification_enabled
    return (is_notification_enabled(space, "api_access", "in_app")
        and personal_enabled(space, user.pk, "api_access", "in_app", event=event))


def notify_reached(space, key, period, label, *, quota=False):
    """``quota`` is a decision 284 space quota (events, bookings, payments); otherwise a 281 channel limit."""
    try:
        from apps.makerspaces.platform import module_enabled
        if not module_enabled(space, "notifications"):
            return
        from apps.notifications.models_inbox import NotificationInboxRow
        from apps.tenant_migration.gate_runtime import tenant_write
        title = gettext("Monthly allowance reached") if quota else gettext("Platform allowance reached")
        summary = (gettext("This space has reached its monthly allowance of %(what)s. New ones are refused until "
                           "next month; anything already started can still be paid, settled and refunded.")
                   if quota else
                   gettext("This space has used the %(what)s allowed by the platform. "
                           "The in-app inbox keeps working; the limited channel is paused until next month.")
                   ) % {"what": gettext(label)}
        message = _summary(space, EVENT, title, summary, key, period, 100)
        with tenant_write(space.pk):
            lock_makerspaces((space.pk,), role="write", for_pii=True)
            for user in recipients(space):
                if not _enabled(space, user, EVENT):
                    continue
                NotificationInboxRow.objects.get_or_create(
                    makerspace=space, user=user,
                    event_key=uuid5(NAMESPACE_URL, f"platform-limit:{space.pk}:{key}:{period}:{user.pk}"),
                    defaults={"feature": "api_access", "event": EVENT, "title": message["subject"], "summary": message["text"],
                              "link": _link_for(space, user)})
    except Exception:
        logger.warning("platform_limit_notice_failed", extra={"makerspace_id": getattr(space, "pk", None)})


WARNING_EVENT = "platform_limit.warning"


def notify_threshold(space, key, label, level, percent, period):
    """In-app notice that ``key`` reached 80 (warning) or 100 (limit reached) percent (decision 328a).

    The inbox ``event_key`` is deterministic per (space, key, level, month, person): a retry or a second sweep
    never double-posts, and the 100 percent notice shares the refusal notice's key so a space never gets both.
    Same recipients and notifications-module gate as ``notify_reached``. Never raises.
    """
    try:
        from apps.makerspaces.platform import module_enabled
        if not module_enabled(space, "notifications"):
            return
        from apps.notifications.models_inbox import NotificationInboxRow
        from apps.tenant_migration.gate_runtime import tenant_write
        full = level >= 100
        title = gettext("Limit reached") if full else gettext("Approaching a limit")
        what = gettext(label)
        summary = (gettext("This space has reached its limit of %(what)s. New ones are refused until the limit is "
                           "raised or usage drops; existing data is untouched. Contact the platform operator to raise it.")
                   if full else
                   gettext("This space has used %(percent)s%% of its limit of %(what)s. At 100%% new ones are refused; "
                           "existing data is untouched. Contact the platform operator if you need more.")
                   ) % {"what": what, "percent": int(percent)}
        if key == "adapter_telemetry_points" and full:
            from apps.devices.telemetry_drops import dropped_since
            lost = dropped_since(space.pk, 7)
            if lost:
                summary += " " + gettext("%(n)s telemetry samples were dropped in the last 7 days because of this limit.") % {"n": lost}
        prefix = "platform-limit" if full else "platform-limit-warning"
        event = EVENT if full else WARNING_EVENT
        message = _summary(space, event, title, summary, key, period, 100 if full else 80)
        with tenant_write(space.pk):
            lock_makerspaces((space.pk,), role="write", for_pii=True)
            for user in recipients(space):
                if not _enabled(space, user, event):
                    continue
                NotificationInboxRow.objects.get_or_create(
                    makerspace=space, user=user,
                    event_key=uuid5(NAMESPACE_URL, f"{prefix}:{space.pk}:{key}:{period}:{user.pk}"),
                    defaults={"feature": "api_access", "event": event, "title": message["subject"],
                              "summary": message["text"], "link": _link_for(space, user)})
    except Exception:
        logger.warning("limit_threshold_notice_failed", extra={"makerspace_id": getattr(space, "pk", None)})
