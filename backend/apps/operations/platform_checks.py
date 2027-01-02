"""Explicit, side-effect-free checks over existing operational signals."""

from dataclasses import dataclass
from datetime import timedelta

from django.utils.translation import gettext

PLATFORM_DATA_URL = "/admin/platform-data"
MAIL_SETTINGS_URL = "/admin/platform?section=email"
FAILURE_IS_NEW = timedelta(hours=24)


def result(key, status, message, link, makerspace_id=None):
    return {"key": key, "status": status, "message": message,
            "fix_url": link, "makerspace_id": makerspace_id}


def backup_check(data, now):
    if data.get("taken_elsewhere") and not data["automatic_enabled"]:
        return [result("backup", "ok", gettext("Backups are made another way."), PLATFORM_DATA_URL)]
    # A managed deployment is backed up by its provider.
    provider = data["status"] == "deployment_backup_requires_host_supervisor"
    # True after a failed backup as well: people switch them off to look later, and forget (r3 F2).
    switched_off = not data["automatic_enabled"] and not provider
    if data["has_error"] or data["status"] == "failed":
        status, message = "error", gettext("The latest deployment backup failed.")
    elif not data["automatic_enabled"]:
        status = "ok" if provider else "warn"
        message = gettext("Run by whoever runs your server") if provider else gettext("Automatic backups are off.")
    elif not data["last_success_at"]:
        status, message = "warn", gettext("No successful scheduled backup has been recorded.")
    else:
        age = now - data["last_success_at"]
        cadence = timedelta(minutes=data["cadence_minutes"])
        status = "error" if age > cadence * 3 else "warn" if age > cadence * 1.5 else "ok"
        message = gettext("Deployment backup is overdue.") if status != "ok" else gettext("Deployment backup is current.")
        if status == "ok" and data.get("files_missing"):  # decision 2459: a warning; the backup itself is good
            status, message = "warn", gettext(
                "The latest deployment backup is complete, but files are missing from the file storage: {count}."
            ).format(count=data["files_missing"])
            if data.get("bucket_emptied"):
                from apps.backup.operator_notice import wrong_bucket_hint
                message = f"{message} {wrong_bucket_hint()}"
    # The daily mail reads this mark: every other state of a backup has its own mail.
    return [{**result("backup", status, message, PLATFORM_DATA_URL), "switched_off": switched_off}]


def offsite_check(data, now):
    if not data:
        return [result("offsite", "warn", gettext("No active offsite destination is configured."), PLATFORM_DATA_URL)]
    state_labels = {
        "never": gettext("Never copied"),
        "pending": gettext("Waiting to upload"),
        "uploading": gettext("Uploading"),
        "bytes_verified": gettext("Bytes verified"),
        "suspect": gettext("Failed its last check"),
        "abandoned": gettext("Abandoned"),
        "deleted": gettext("Deleted by retention"),
    }
    results = []
    for row in data:
        state = row["state"]
        status = "error" if row["has_error"] or state in {"abandoned", "suspect"} else "ok" if state == "bytes_verified" else "warn"
        template = (
            gettext("Offsite destination {name} needs attention. Latest copy: {state}.")
            if row["has_error"] else gettext("Offsite destination {name}. Latest copy: {state}.")
        )
        message = template.format(name=row["name"], state=state_labels.get(state) or gettext("Unknown"))
        results.append(result("offsite", status, message, PLATFORM_DATA_URL))
    return results


def scheduler_check(data, now):
    messages = {
        "ok": gettext("{name}: recent execution recorded."),
        "warn": gettext("{name}: no execution within three times its cadence."),
        "error": gettext("{name}: latest execution failed."),
    }
    # Some rows of a run failed: say how many, in which job, and what went wrong first.
    partly = gettext("{name}: the last run finished, but not everything worked. Failed entries: {count} ({job}, {error}). "
                     "The next run tries them again.")
    return [result("scheduler", row["status"], (partly if row.get("failure") else messages[row["status"]]).format(
        name=row["name"], **(row.get("failure") or {})),
                   "/admin/platform-dashboard#scheduler") for row in data]


def disk_check(data, now):
    if data is None:
        return []  # no server disk of our own
    free = int(data["free_percent"])
    status = "error" if data["free_percent"] < 5 else "warn" if data["free_percent"] < 15 else "ok"
    message = gettext("The disk of the server has {percent} % free space.").format(percent=free)
    return [result("disk_space", status, message, "/admin/platform-dashboard")]


def platform_email_check(data, now):
    if data["configured"]:
        return [result("platform_email", "ok", gettext("A mail server is set up."), MAIL_SETTINGS_URL)]
    return [result("platform_email", "warn", gettext("No mail server is set up, so this server sends no e-mail."),
                   MAIL_SETTINGS_URL)]


def _tenant_result(data, key, status, message, tab="settings/health"):
    space = data["space"]
    return [result(key, status, gettext("{space_name}: {message}").format(space_name=space.name, message=message),
                   f"/m/{space.slug}/admin/{tab}", space.pk)]


def _still_failing(failed_at, sent_at, now):
    """The newest failure is an error only while it is new and nothing was delivered after it.

    Failed rows are kept for a year, so a count alone mailed the superadmins every day (persona-fx-backup-r2 F2).
    """
    return bool(failed_at) and now - failed_at < FAILURE_IS_NEW and (not sent_at or failed_at >= sent_at)


def email_check(data, now):
    if "email" not in data["space"].enabled_modules:
        return _tenant_result(data, "email", "ok", gettext("email module is disabled."))
    health = data["health"]
    email, smtp = health["email"], health["smtp"]
    if email.get("status") == "error" or smtp.get("status") == "error":
        status, message = "error", gettext("email health reports an error.")
    elif email.get("failed") and _still_failing((email.get("last_failure") or {}).get("created_at"),
                                                email.get("last_sent_at"), now):
        status, message = "error", gettext("failed email deliveries need attention.")
    elif (email.get("status") != "ok" or smtp.get("status") != "ok"
          or not smtp.get("configured")):
        status, message = "warn", gettext("email is unconfigured, stalled or could not be checked.")
    elif email.get("failed"):
        status, message = "warn", gettext("some emails could not be delivered.")
    else:
        status, message = "ok", gettext("email delivery is healthy.")
    return _tenant_result(data, "email", status, message,
                          "email-log" if email.get("failed") else "settings/integrations")


def telegram_check(data, now):
    if "telegram" not in data["space"].enabled_modules:
        return _tenant_result(data, "telegram", "ok", gettext("Telegram module is disabled."), "api-access")
    health = data["health"]
    chat = health["chat_destinations"]
    destinations = [r for r in chat.get("destinations", []) if r["channel"] == "telegram"]
    rooms = [r for r in destinations if r["is_active"]]
    legacy = chat.get("legacy_deliveries", {}).get("telegram", {})
    failed = [r for r in (legacy, *rooms) if r.get("failed")]
    failing = any(_still_failing((r.get("last_failure") or {}).get("at"), r.get("last_sent_at"), now) for r in failed)
    # Existing destinations suppress legacy delivery, including inactive ones.
    configured = all(r.get("configured") for r in rooms) if rooms else (
        not destinations and health["telegram"].get("configured")
    )
    status = "error" if failing or health["telegram"].get("status") == "error" else (
        "warn" if not configured or chat.get("status") == "unknown"
        or health["telegram"].get("status") != "ok" else "past" if failed else "ok"
    )
    if status == "past":
        return _tenant_result(data, "telegram", "warn", gettext("some Telegram messages could not be delivered."), "api-access")
    return _tenant_result(data, "telegram", status, {
        "ok": gettext("Telegram delivery is healthy."),
        "warn": gettext("Telegram is unconfigured or could not be checked."),
        "error": gettext("Telegram delivery needs attention."),
    }[status], "api-access")


def storage_check(data, now):
    row = next(r for r in data["usage"]["resources"] if r["key"] == "storage")
    used, limit = row["used"], row["limit"]
    status = "ok"
    if limit is not None:
        if used > limit:
            status = "error"
        elif limit > 0 and used >= limit * 0.9:
            status = "warn"
    return _tenant_result(data, "storage", status, {
        "ok": gettext("storage is within its allowance."),
        "warn": gettext("storage is at least 90% of its allowance."),
        "error": gettext("storage is over its allowance."),
    }[status], "usage")


def domain_check(data, now):
    space = data["space"]
    status = "ok"
    if space.frontend_domain:
        status = {"verified": "ok", "pending": "warn", "failed": "error"}.get(
            space.frontend_domain_status, "warn",
        )
    return _tenant_result(data, "domain", status, {
        "ok": gettext("custom domain is verified or not configured."),
        "warn": gettext("custom domain verification is pending."),
        "error": gettext("custom domain verification failed."),
    }[status], "settings/branding")


@dataclass(frozen=True)
class PlatformProblemCheck:
    key: str
    scope: str
    evaluate: object


PROBLEM_CHECKS = (
    PlatformProblemCheck("backup", "platform", backup_check),
    PlatformProblemCheck("offsite", "platform", offsite_check),
    PlatformProblemCheck("scheduler", "platform", scheduler_check),
    PlatformProblemCheck("disk_space", "platform", disk_check),
    PlatformProblemCheck("platform_email", "platform", platform_email_check),
    PlatformProblemCheck("email", "tenant", email_check),
    PlatformProblemCheck("telegram", "tenant", telegram_check),
    PlatformProblemCheck("storage", "tenant", storage_check),
    PlatformProblemCheck("domain", "tenant", domain_check),
)
