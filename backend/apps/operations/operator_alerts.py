"""Overdue backups, a silent scheduler and a refused CAPTCHA key, found by the web process (decision 2286).

Everything else that could report these runs on the scheduler, so a stopped one says nothing. The check
runs when a superadmin's console asks for its notices and when the container asks whether it is ready,
remembers its answer for a few minutes, and mails the superadmins at most once a day across processes.
"""
import logging
import threading
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.db import connections
from django.db.models import Max, Q
from django.utils import timezone
from django.utils.translation import gettext

from apps.accounts.turnstile import refused_by_cloudflare
from apps.operations.first_seen import first_seen
from apps.operations.models_scheduling import PeriodicTaskRun

logger = logging.getLogger(__name__)

CACHE_KEY = "operations:operator-alerts"
CACHE_SECONDS = 300
MARKER = "operator-alert:sent"
BACKUP_AFTER = timedelta(hours=36)  # one and a half daily cycles, as the runbook and the dashboard warn
SILENT_AFTER = timedelta(hours=2)  # most tasks run every few minutes; a host cron may only tick hourly
ONCE_A = timedelta(hours=24)
RETRY_AFTER = timedelta(hours=1)  # the pause after a day's mail that could not be handed over
# Since when this server has been running normally. Kept in the cache, not in the database: a restored
# old database must not bring an old time back.
CLOCK_KEY = "operations:operator-alerts:clock"
CLOCK_SECONDS = 30 * 24 * 3600
OFF_FOR = timedelta(minutes=30)  # unseen for longer means it was off; a restart is shorter than this


def _recovery():
    """``(mode, generation)`` of the recovery gate."""
    from apps.backup.models import DeploymentRecoveryState

    return DeploymentRecoveryState.objects.filter(pk=1).values_list("mode", "auth_generation").first() or (
        "normal", None)


def _running_since(now):
    """When the current uninterrupted run began, or None while the recovery gate is on.

    A start after being off, and a restore (which changes the generation), begin it again. A short
    restart does not, so a server that restarts every hour still finds a stopped scheduler.
    """
    mode, generation = _recovery()
    if mode != "normal":
        cache.delete(CLOCK_KEY)
        return None
    clock = cache.get(CLOCK_KEY)
    if clock is None or clock["generation"] != str(generation) or now - clock["seen"] > OFF_FOR:
        clock = {"since": now, "generation": str(generation)}
    cache.set(CLOCK_KEY, {**clock, "seen": now}, CLOCK_SECONDS)
    return clock["since"]


def evaluate(now=None):
    """``{"backup": ok|off|overdue|external, "scheduler": ok|silent}``."""
    from apps.backup.models import PlatformBackupSettings
    from apps.operations.management.commands.run_scheduled_tasks import SCHEDULED_TASKS

    now = now or timezone.now()
    running = _running_since(now)
    if settings.SPACEWORKS_DEPLOYMENT_MODE == "managed":
        backup = "external"  # the provider takes and watches them
    else:
        config = PlatformBackupSettings.objects.filter(pk=1).first()
        if config is None or not config.automatic_backups_enabled:
            backup = "external" if settings.BACKUPS_TAKEN_ELSEWHERE else "off"
        elif running is None:
            backup = "ok"
        else:
            since = config.last_success_at or first_seen(["backup"], now)["backup"]
            # The backup's own age decides: a server switched off every night never runs for 36 hours.
            # The grace after a start lets a missed run catch up first.
            late = now - since > BACKUP_AFTER and now - running > SILENT_AFTER
            backup = "overdue" if late else "ok"
    if running is None:
        return {"backup": backup, "scheduler": "ok"}
    latest = PeriodicTaskRun.objects.filter(
        name__in=[name for name, _path, _minutes in SCHEDULED_TASKS],
    ).aggregate(latest=Max("last_run_at"))["latest"] or first_seen(["scheduler"], now)["scheduler"]
    return {"backup": backup, "scheduler": "silent" if now - max(latest, running) > SILENT_AFTER else "ok"}


def check():
    """The current state, mailing if something is wrong. Never fails the request that asked."""
    try:
        state = cache.get(CACHE_KEY)
        if state is None:
            state = evaluate()
            if refused_by_cloudflare():
                state["captcha"] = "refused"
            cache.set(CACHE_KEY, state, CACHE_SECONDS)
            if state["backup"] == "overdue" or state["scheduler"] == "silent" or "captcha" in state:
                notify(state)
        return state
    except Exception as exc:  # noqa: BLE001 - a notice must not break readiness or the console
        logger.warning("operator_alert_check_failed", extra={"error_class": type(exc).__name__})
        return None


def installer_account_id():
    """The platform account ``setup_instance`` made from the address the installer asked the owner for."""
    from apps.accounts.models import User

    return User.objects.filter(account_kind="platform", is_superuser=True).order_by("pk").values_list(
        "pk", flat=True).first()


def recipients():
    """Superadmins with a verified address, and the server owner even before verifying theirs."""
    from apps.accounts.models import User
    from apps.accounts.platform_notice_preferences import enabled
    from apps.integrations.email_preferences import suppressed

    rows = User.objects.filter(
        Q(is_superuser=True) | Q(role="superadmin"), is_active=True, access_status="active",
        is_tenant_dump_stub=False, retired_at__isnull=True, merged_into__isnull=True,
    ).filter(Q(email_verified_at__isnull=False) | Q(pk=installer_account_id()))
    return [user for user in rows.order_by("pk")
            if user.email and user.email != "admin@example.com"  # setup's placeholder
            and enabled(user, "platform.backup_failed") and not suppressed(None, user.email)]


def _claim(now):
    """True for exactly one process a day: the conditional update is the lock."""
    PeriodicTaskRun.objects.get_or_create(name=MARKER, defaults={"last_run_at": now - ONCE_A - ONCE_A})
    return bool(PeriodicTaskRun.objects.filter(name=MARKER, last_run_at__lte=now - ONCE_A).update(last_run_at=now))


def _messages(state):
    from apps.integrations.email import email_enabled, platform_mail_connection
    from config.locale_resolution import override_for

    if not email_enabled():  # a console backend "sends" to the log and nobody reads it there
        return []
    connection, sender = platform_mail_connection()
    messages = []
    for user in recipients():
        with override_for(user=user):
            lines = []
            if state["backup"] == "overdue":
                lines.append(gettext("No backup has succeeded within its expected time."))
            if state["scheduler"] == "silent":
                lines.append(gettext("Scheduled jobs have shown no sign of life: backups, reminders "
                                     "and other background work are not running."))
            if "captcha" in state:
                lines.append(gettext("Cloudflare refuses the CAPTCHA key of this server, so everyone who is asked for "
                                     "the CAPTCHA cannot sign in. Correct TURNSTILE_SECRET_KEY, or remove both "
                                     "TURNSTILE keys, and restart the server. The sign-in page of the platform console "
                                     "(/control/) never asks for it."))
            if state["backup"] == "overdue" or state["scheduler"] == "silent":
                lines.append(gettext("Check that the scheduler and worker are running, then sign in to the "
                                     "console. This reminder is sent once a day until it is fixed."))
            if state["backup"] == "overdue":
                lines.append(gettext('Automatic backups are set in the platform console, under "Backup & '
                                     'restore".'))
            lines.append(gettext('To stop these e-mails, open "My notification channels" under Notifications '
                                 'and untick "Deployment backup failed". This also stops the e-mail about a '
                                 'failed backup.'))
            messages.append(EmailMultiAlternatives(
                subject=gettext("Your server needs attention"), body="\n\n".join(lines),
                from_email=sender, to=[user.email], connection=connection))
    return messages


def notify(state, now=None):
    now = now or timezone.now()
    if not _claim(now):
        return
    try:
        messages = _messages(state)
    except Exception:
        _release(now)
        raise
    if messages:
        _start(lambda: _send(messages, now))
    else:
        _release(now)


def _release(claimed_at):
    """Nothing was handed over, so the day is not used up: open it again after a pause."""
    PeriodicTaskRun.objects.filter(name=MARKER, last_run_at=claimed_at).update(
        last_run_at=claimed_at - ONCE_A + RETRY_AFTER)


def _start(job):
    """Off the request thread: the readiness probe times out long before a slow mail server does."""
    def run():
        try:
            job()
        finally:
            connections.close_all()

    threading.Thread(target=run, daemon=True, name="operator-alert").start()


def _send(messages, claimed_at):
    sent = 0
    for message in messages:
        try:
            sent += message.send()
        except Exception as exc:  # noqa: BLE001 - one refused address must not stop the others
            logger.warning("operator_alert_send_failed", extra={"error_class": type(exc).__name__})
    if sent:
        logger.info("operator_alert_sent", extra={"total": sent})
    else:
        _release(claimed_at)
