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


def is_limit_refusal(exc):
    codes = str(getattr(exc, "get_codes", lambda: "")())
    return "quota" in codes or "limit" in codes


def notify_series_blocked(space, series):
    with override_for(makerspace=space):
        emit_notification(
            space, event="series.generation_blocked", level="warning", url_path=local_link(space, "admin", "events"),
            title=gettext("New dates of a series were not created"),
            body=gettext("%(name)s has no new dates because this space has reached its limit of events. Finish or "
                         "remove events, or ask the platform operator to raise the limit. The dates are then "
                         "created automatically.") % {"name": series.title})
