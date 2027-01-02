"""Staff notices for scheduled work a space limit stopped: once, with the reason and what to do."""
from datetime import UTC, datetime, timedelta

from django.utils.html import escape
from django.utils.translation import gettext

from apps.integrations.notification_links import local_link
from apps.makerspaces.local_time import clock_text
from apps.managed_hosting.space_quotas import SpaceQuotaReached
from apps.notifications.emit import emit_notification
from config.locale_resolution import override_for


def notify_stocktake_skipped(space, schedule):
    with override_for(makerspace=space):  # a makerspace-wide row has no recipient
        emit_notification(
            space, event="stocktake.scheduled", level="warning", url_path=local_link(space, "admin", "stocktake"),
            title=gettext("A scheduled stocktake was skipped"),
            body=gettext("%(name)s was not opened because this space has used its monthly allowance of stocktake "
                         "sessions. Ask the platform operator to raise it. The schedule continues with its next "
                         "date.") % {"name": schedule.name})


LIMIT_CODES = frozenset({"quota_reached", "limit_reached", "plan_limit_reached"})


def _codes(exc):
    pending = [getattr(exc, "get_codes", lambda: None)()]
    while pending:
        item = pending.pop(0)
        if isinstance(item, dict):
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
        elif item:
            yield str(item)


def is_limit_refusal(exc):
    return not LIMIT_CODES.isdisjoint(_codes(exc))


def generation_error_code(exc):
    """What a failed series run records: one code per cause, because a new code is a new fault and is
    told again, and the notice takes its advice from it (every ``ValidationError`` is by default "invalid")."""
    if isinstance(exc, SpaceQuotaReached) and exc.key == "events_monthly":
        return "monthly_limit_reached"
    codes = set(_codes(exc))
    if "plan_limit_reached" in codes:
        return "plan_monthly_limit_reached" if getattr(exc, "monthly", False) else "plan_limit_reached"
    if is_limit_refusal(exc):
        return "limit_reached"
    return next(_codes(exc), getattr(exc, "default_code", exc.__class__.__name__))[:64]


def _next_month(space):
    """When the monthly counts (kept in UTC) start again, written on the space's clock."""
    following = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0) + timedelta(days=32)
    return clock_text(space.timezone, following.replace(day=1))


def series_failure_reason(series):
    """Why a limit stopped this series and what helps; "" for any other fault."""
    space, code = series.makerspace, series.last_generation_error_code
    with override_for(makerspace=space):
        if code == "limit_reached":
            return gettext("This space has reached its limit of published events that have not ended yet. Finish "
                           "or cancel events, or ask the platform operator to raise the limit. The dates are then "
                           "created automatically.")
        if code == "monthly_limit_reached":
            return gettext("This space has used its monthly allowance of events. It starts again on %(date)s. Wait "
                           "until then, or ask the platform operator to raise it. The dates are then created "
                           "automatically.") % {"date": _next_month(space)}
        if code == "plan_limit_reached":
            return gettext("This space has reached the number of events included in its plan. Ask the platform "
                           "operator to change the plan. The dates are then created automatically.")
        if code == "plan_monthly_limit_reached":
            return gettext("This space has used the monthly allowance of events included in its plan. It starts "
                           "again on %(date)s. Wait until then, or ask the platform operator to change the plan. "
                           "The dates are then created automatically.") % {"date": _next_month(space)}
    return ""


def with_reason(rendered, series):
    """A rendered failure mail or room text with the reason under it."""
    reason = series_failure_reason(series)
    if not reason:
        return rendered
    html = rendered.get("html_body") or ""
    return {**rendered, "text_body": f"{rendered['text_body'].rstrip()}\n{reason}\n",
            "html_body": f"{html}<p>{escape(reason)}</p>" if html else html}
