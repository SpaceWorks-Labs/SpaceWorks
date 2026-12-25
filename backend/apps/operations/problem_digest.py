"""One daily mail to the superadmins about what the platform checks found (decision 2113, persona-fx-backup F4).

Runs inside the 15-minute check task. An error is mailed at once and again every day it lasts. A warning is
mailed once, and only after it lasted some hours: an offsite copy is "waiting to upload" after every backup.
The state of a backup and a silent scheduler have their own mails (operator_alerts, "Deployment backup failed").
"""
import logging
from datetime import timedelta

from django.core.cache import cache
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.operations.models_scheduling import PeriodicTaskRun
from apps.operations.operator_alerts import recipients

logger = logging.getLogger(__name__)

MARKER = "platform-problems:mailed"
SEEN_KEY = "operations:platform-problems:warnings"
SEEN_SECONDS = 30 * 24 * 3600
ONCE_A = timedelta(hours=24)
RETRY_AFTER = timedelta(hours=1)
WARNING_LASTS = timedelta(hours=6)
MOST_LINES = 20


def _groups(results):
    """The worst status of each check (and space), with its messages."""
    groups = {}
    for row in results:
        if row["key"] == "backup":
            continue
        group = groups.setdefault(f"{row['key']}:{row['makerspace_id'] or ''}", {"error": [], "warn": []})
        if row["status"] in group:
            group[row["status"]].append(row["message"])
    return groups


def _warnings(groups, now):
    """Since when each warning lasts and whether it was mailed. A check that is fine again starts over."""
    seen = {key: value for key, value in (cache.get(SEEN_KEY) or {}).items() if key not in groups or groups[key]["warn"]}
    for key, group in groups.items():
        if group["warn"]:
            seen.setdefault(key, {"since": now, "told": False})
    cache.set(SEEN_KEY, seen, SEEN_SECONDS)
    return seen


def send_problem_digest(snapshot):
    """The number of superadmins mailed. Never fails the check that found the problems."""
    try:
        return _send(snapshot["results"], snapshot["checked_at"])
    except Exception as exc:  # noqa: BLE001 - the checks themselves must still be recorded
        logger.warning("platform_problem_digest_failed", extra={"error_class": type(exc).__name__})
        return 0


def _send(results, now):
    groups = _groups(results)
    seen = _warnings(groups, now)
    errors = [line for group in groups.values() for line in group["error"]]
    due = [key for key, group in groups.items()
           if group["warn"] and not seen[key]["told"] and now - seen[key]["since"] >= WARNING_LASTS]
    if not errors and not due:
        return 0
    people = [user.email for user in recipients()]
    if not people or not _claim(now):
        return 0
    sent = _mail(errors + [line for key in due for line in groups[key]["warn"]], people)
    if not sent:  # nothing left the server: try again in an hour, not tomorrow
        PeriodicTaskRun.objects.filter(name=MARKER, last_run_at=now).update(last_run_at=now - ONCE_A + RETRY_AFTER)
        return 0
    cache.set(SEEN_KEY, {key: {**value, "told": value["told"] or key in due} for key, value in seen.items()}, SEEN_SECONDS)
    audit.record(None, "backup.operator_notice_sent",
                 meta={"notice": "platform_problems", "scope": "deployment", "recipients": sent})
    return sent


def _claim(now):
    """True for one run a day: the conditional update is the lock."""
    PeriodicTaskRun.objects.get_or_create(name=MARKER, defaults={"last_run_at": now - ONCE_A})
    return bool(PeriodicTaskRun.objects.filter(name=MARKER, last_run_at__lte=now - ONCE_A).update(last_run_at=now))


def _mail(lines, people):
    from apps.backup.operator_notice import console_url, notify_superadmins

    text = "\n".join(f"- {line}" for line in lines[:MOST_LINES])
    if len(lines) > MOST_LINES:
        text += "\n" + gettext("And {count} more.").format(count=len(lines) - MOST_LINES)
    return notify_superadmins(
        gettext("Your server needs attention"),
        "\n\n".join((gettext("The checks of your server found this:"), text,
                     gettext("Open the platform dashboard: {url}").format(url=console_url("/admin/platform-dashboard")),
                     gettext("This mail comes at most once a day. To stop these e-mails, open \"My notification channels\" "
                             "under Notifications and untick \"Deployment backup failed\"."))),
        event="platform_problems", emails=people)
