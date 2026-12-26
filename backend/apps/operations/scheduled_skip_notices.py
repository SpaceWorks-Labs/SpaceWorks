"""Staff notices for scheduled work a space limit stopped: once, with the reason and what to do."""
from django.utils.translation import gettext

from apps.integrations.notification_links import local_link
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
    """What a failed series run records. A new code is a new fault and is told again, so a limit and
    another refusal must never share one (every ``ValidationError`` is by default just "invalid")."""
    if is_limit_refusal(exc):
        return "limit_reached"
    return next(_codes(exc), getattr(exc, "default_code", exc.__class__.__name__))[:64]


def notify_series_blocked(space, series):
    with override_for(makerspace=space):
        emit_notification(
            space, event="event.series_generation_blocked", level="warning", url_path=local_link(space, "admin", "events"),
            title=gettext("New dates of a series were not created"),
            body=gettext("%(name)s has no new dates because this space has reached its limit of events. Finish or "
                         "remove events, or ask the platform operator to raise the limit. The dates are then "
                         "created automatically.") % {"name": series.title})
