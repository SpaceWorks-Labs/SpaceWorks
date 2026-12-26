"""Retry stuck outbound mail, for a deployment with no Celery worker.

With no broker, `CELERY_TASK_ALWAYS_EAGER` makes delivery run inline inside the request
that triggered it. That works, but it means a slow or briefly-unreachable SMTP host is
paid for by a member's request -- and when it fails there is no worker to retry it, so
the `EmailLog` row sits at FAILED until a human opens the email log and clicks Retry.

Driven by the same cron as `run_scheduled_tasks`:

    */30 * * * *  python manage.py flush_email_outbox

Routes through `retry_email_log`, never around it: that service holds the encryption
write fence, the stale-claim rule that stops an in-flight SENDING row being
double-delivered, and the audit entry. A command that re-enqueued rows directly would
skip all three, and double-delivering a return reminder is exactly the failure this is
meant to prevent.
"""

import logging
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from apps.integrations.delivery_sources import SOURCES
from apps.integrations.models import EmailLog
from apps.integrations.dispatch_admit import terminal_quota_refusals
from apps.integrations.mail_retry_policy import only_a_person_may_repeat
from apps.integrations.services import EmailRetryError, retry_email_log
from apps.integrations.stale_pending import NOT_SENT_IN_TIME, recover

logger = logging.getLogger(__name__)
# Rows examined per run, as a multiple of --limit: a window full of refused rows ends the run
# instead of reading every failed row in it (line-messages-01-r2, R2-F2).
SCAN_FACTOR = 20


class Command(BaseCommand):
    help = "Re-enqueue failed or stalled outbound email (for deployments with no worker)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--max-age-hours",
            type=int,
            default=24,
            help="Ignore rows older than this. Default 24.",
        )
        parser.add_argument("--limit", type=int, default=100, help="Rows per run. Default 100.")

    def handle(self, *args, **options):
        from django.conf import settings
        if getattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full") == "free":
            import time
            from apps.integrations.mail_providers.outbox import drain
            from apps.operations.cloud_runtime import writer
            with writer("job") as fence:
                result = drain(monotonic_deadline=time.monotonic() + settings.FREE_TICK_BUDGET_SECONDS,
                               guard=fence, limit=20)
            self.stdout.write(str(result["processed"]))
            return
        cutoff = timezone.now() - timedelta(hours=options["max_age_hours"])
        retry_content = ~Q(text_body="", html_body="") | Q(source_kind__in=SOURCES)
        rows = (
            EmailLog.objects.filter(
                retry_content,
                status__in=[EmailLog.Status.FAILED, EmailLog.Status.SENDING],
                updated_at__gte=cutoff,
            )
            .exclude(terminal_quota_refusals())
            .exclude(error=NOT_SENT_IN_TIME)
            .exclude(
                source_kind="notification.envelope",
                source_metadata__has_key="canonical_acceptance",
                source_metadata__canonical_acceptance__in=["sending", "unknown"],
            )
            .order_by("updated_at", "pk")
        )

        retried = skipped = scanned = 0
        scan_limit = options["limit"] * SCAN_FACTOR
        for log in rows.iterator(chunk_size=100):
            if retried >= options["limit"] or scanned >= scan_limit:
                break
            scanned += 1
            if only_a_person_may_repeat(log):
                skipped += 1
                continue
            try:
                retry_email_log(None, log)
            except EmailRetryError:
                skipped += 1
            except Exception as exc:
                skipped += 1
                logger.warning("email_outbox_retry_unavailable", extra={
                    "email_log_id": log.pk, "failure_type": type(exc).__name__,
                })
            else:
                retried += 1
        bounded = f", scan bound {scan_limit} reached" if scanned >= scan_limit else ""
        waited = recover(options["limit"])  # rows whose worker stopped before the send, chat included
        late = f", waiting: {waited['sent']} sent, {waited['closed']} closed" if any(waited.values()) else ""
        self.stdout.write(self.style.SUCCESS(f"retried {retried}, skipped {skipped}{bounded}{late}"))
