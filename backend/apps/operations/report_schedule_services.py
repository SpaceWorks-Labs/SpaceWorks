"""Check live sources before claiming; build, store and deliver admitted report schedules."""
from django.utils.translation import gettext
from apps.operations.cloud_jobs import bounded
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.accounts import rbac
from apps.audit import services as audit
from apps.core.lock_order import lock_audited_rows, lock_makerspaces
from apps.integrations.dispatch import dispatch_email
from apps.integrations.dispatch_destination import deliver_text_to_destination
from apps.integrations.transient_mail import accepted
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.operations import reports
from apps.operations.models_report_schedules import ReportDelivery, ReportSchedule, advance_next_run
from apps.operations.report_delivery_retention import queue_report_file, sweep_report_files
from apps.operations.report_delivery_storage import (
    delete_report_object,
    report_object_key,
    signed_download_url,
    store_report_object,
)
from apps.operations.report_exports import csv_bytes, xlsx_bytes
from apps.operations.report_exports_provenance import build_provenance, export_filters
from apps.operations.report_registry import REPORT_REGISTRY
from apps.operations.report_schedule_rules import condition_matches, recipient_emails, validate_condition
from apps.operations.report_scope import eligible_makerspace_ids
from apps.operations.report_sources import source_enabled
from apps.operations.views_report_helpers import date_range_from_dates
from apps.tenant_migration.gate_runtime import fanout_tenant_write
from config.locale_resolution import override_for

logger = logging.getLogger(__name__)

NOTIFICATION_FEATURE = "reports"
NOTIFICATION_EVENT = "scheduled_report"
PAYMENT_FILTER_KEYS = ("status", "subject_type")


def run_report_schedules(*, now=None, limit=50):
    limit = max(int(limit), 1)
    now = now or timezone.now()
    # Archived and reports-disabled makerspaces never run: the same
    # eligibility the aggregate reports use, applied before any row is claimed.
    due = rbac.scope_for_scheduled_work(ReportSchedule.objects.all()).filter(
        is_active=True, next_run_at__lte=now, makerspace_id__in=eligible_makerspace_ids(),
    ).order_by("next_run_at", "pk").only("pk", "makerspace_id")
    counts = {"delivered": 0, "failed": 0, "skipped": 0}
    for schedule in bounded.page(due, "report-schedules"):
        with fanout_tenant_write(
            schedule.makerspace_id, operation="report_schedule", counts=counts
        ) as should_process:
            if not should_process:
                continue
            try:
                run_schedule(schedule.pk, now=now, counts=counts)
            except Exception as exc:  # noqa: BLE001 - one schedule must never stop the sweep
                logger.error("report_schedule_run_failed", extra={"schedule_id": schedule.pk, "error_type": type(exc).__name__})
                counts["failed"] += 1
        if not bounded.active() and counts["delivered"] + counts["failed"] >= limit:
            break
    sweep_report_files(now, delete_object=delete_report_object)
    return counts


def run_schedule(schedule_id, *, now=None, counts=None, force=False, actor=None):
    """Claim and run one schedule. `force` runs it now regardless of `next_run_at`."""
    now = now or timezone.now()
    counts = counts if counts is not None else {"delivered": 0, "failed": 0, "skipped": 0}
    schedule = _claim(schedule_id, now, force, counts, actor=actor)
    if schedule is None:
        return None
    definition = REPORT_REGISTRY.get(schedule.report_key)
    reason = _skip_reason(schedule, definition)
    if reason:
        audit.record(
            actor, "report_schedule.skipped", makerspace=schedule.makerspace, target=schedule,
            meta={"schedule_id": schedule.pk, "reason": reason},
        )
        counts["skipped"] += 1
        return None
    delivery = _build_and_deliver(schedule, definition, now, actor)
    if delivery is None:
        counts["skipped"] += 1
        return None
    counts["delivered" if delivery.status == ReportDelivery.Status.SENT else "failed"] += 1
    return delivery


def _claim(schedule_id, now, force, counts, *, actor=None):
    with transaction.atomic():
        # Lock the schedule so a skipped occurrence advances exactly once.
        queryset = (
            rbac.scope_for_scheduled_work(ReportSchedule.objects.all())
            .filter(pk=schedule_id, is_active=True)
        )
        if not force:
            queryset = queryset.filter(next_run_at__lte=now)
        schedule = lock_audited_rows(queryset, role="write", skip_locked=True, of=("self",)).first()
        if schedule is None:
            return None
        definition = REPORT_REGISTRY.get(schedule.report_key)
        reason = _source_skip_reason(schedule, definition)
        if reason and force:
            counts["skipped"] += 1
            return None
        if schedule.next_run_at <= now:
            schedule.next_run_at = advance_next_run(
                schedule.next_run_at, schedule.cadence, now, makerspace=schedule.makerspace)
        if reason:
            schedule.save(update_fields=["next_run_at", "updated_at"])
            audit.record(actor, "report_schedule.skipped", makerspace=schedule.makerspace, target=schedule,
                         meta={"schedule_id": schedule.pk, "reason": reason})
            counts["skipped"] += 1
            return None
        schedule.last_run_at = now
        schedule.save(update_fields=["next_run_at", "last_run_at", "updated_at"])
    return schedule


def _skip_reason(schedule, definition):
    if any(key in (schedule.filters or {}) for key in ("subject_kind", "subject_id")):
        return "subject_filter_not_schedulable"
    if definition is None or definition.platform_only or not definition.exportable or not definition.schedulable:
        return "report_unavailable"
    if schedule.format not in definition.allowed_formats:
        return "format_not_allowed"
    if reason := _source_skip_reason(schedule, definition):
        return reason
    creator = schedule.created_by
    from apps.admin_api.permissions import active_user
    if creator is None or not active_user(creator) or not rbac.can(creator, definition.required_action, schedule.makerspace_id):
        return "creator_lacks_action"
    return ""


def _source_skip_reason(schedule, definition):
    if not module_enabled(schedule.makerspace, "reports"):
        return "module_disabled:reports"
    # A capability-gated report stops running while its switch is off (#95).
    if definition and definition.required_feature and not feature_enabled(schedule.makerspace, definition.required_feature):
        return f"feature_disabled:{definition.required_feature}"
    for module in definition.required_modules if definition else ():
        if not source_enabled(schedule.makerspace, module):
            return f"module_disabled:{module}"
    if schedule.makerspace_id not in eligible_makerspace_ids():
        return "makerspace_not_report_eligible"
    return ""


def schedule_inputs(schedule, now):
    """Translate the stored filters into exactly what the manual export view passes."""
    filters = dict(schedule.filters or {})
    from .report_definitions_machines import MACHINE_REPORT_KEYS
    window_days = filters.get("window_days")
    if window_days:
        date_range = (now - timedelta(days=int(window_days)), now)
    else:
        # Keep calendar labels for builders to resolve in the source space,
        # exactly as the preview/download and organization paths do.
        date_range = date_range_from_dates(
            parse_date(filters.get("start") or "") if filters.get("start") else None,
            parse_date(filters.get("end") or "") if filters.get("end") else None,
            makerspace=schedule.makerspace if schedule.report_key in MACHINE_REPORT_KEYS else None,
        )
    report_filters = {}
    if schedule.report_key in {"payment-reconciliation", "payments-ledger", "revenue-over-time", "cash-book", "accounting-journal"}:
        report_filters = {key: filters[key] for key in PAYMENT_FILTER_KEYS if filters.get(key)}
    if schedule.report_key == "member-retention" and filters.get("months"):
        report_filters["months"] = filters["months"]
    return date_range, report_filters


def _build_and_deliver(schedule, definition, now, actor):
    makerspace = schedule.makerspace
    errors, object_key, built = [], "", False
    try:
        from .cloud_jobs.admission import assert_report
        assert_report(schedule)
        date_range, report_filters = schedule_inputs(schedule, now)
        provenance = build_provenance(
            definition.key, version=definition.version, makerspace_id=makerspace.id,
            generated_by=f"schedule:{schedule.pk}", now=now, timezone_name=makerspace.timezone,
            filters=export_filters(
                date_range=date_range, report_filters=report_filters, grain=schedule.grain,
            ),
        )
        rows = reports.report_rows(
            definition.key, makerspace.id, date_range=date_range,
            limit=501 if settings.SPACEWORKS_DEPLOYMENT_PROFILE == "free" else None,
            actor=schedule.created_by,
            report_filters=report_filters, grain=schedule.grain,
        )
        if settings.SPACEWORKS_DEPLOYMENT_PROFILE == "free" and len(rows) > 500:
            raise ValueError("This report exceeds the free profile's 500-row export limit.")
        condition = validate_condition(schedule.condition, definition)
        if not condition_matches(condition, rows):
            audit.record(actor, "report_schedule.skipped", makerspace=makerspace, target=schedule,
                         meta={"schedule_id": schedule.pk, "reason": "condition_not_met"})
            return None
        render = xlsx_bytes if schedule.format == ReportSchedule.Format.XLSX else csv_bytes
        payload = render(rows, provenance=provenance)
        key = report_object_key(makerspace.id, definition.key, schedule.format)
        store_report_object(key, payload, schedule.format)
        object_key = key
        url = signed_download_url(key, now.date())
        built = True
    except Exception as exc:  # noqa: BLE001 - recorded on the delivery row instead
        logger.error("report_schedule_build_failed", extra={"schedule_id": schedule.pk, "error_type": type(exc).__name__})
        errors.append(f"build:{type(exc).__name__}")
    with transaction.atomic():
        lock_makerspaces((makerspace.pk,), role="write", for_pii=True)
        if not ReportSchedule.objects.select_for_update().filter(pk=schedule.pk, makerspace=makerspace).exists():
            _, created = queue_report_file(makerspace, object_key, now)
            if created:
                audit.record(actor, "report_schedule.file_cleanup_queued", makerspace=makerspace, target=schedule)
            return None
        delivery = ReportDelivery.objects.create(
            schedule=schedule, object_key=object_key,
            status=ReportDelivery.Status.FAILED, error="; ".join(errors)[:2000] or "interrupted",
            expires_at=(
                now + timedelta(seconds=settings.REPORT_DELIVERY_URL_TTL_SECONDS) if object_key else None
            ),
        )
        if built:
            from .notifications_p2_reports import notify_report
            notify_report(delivery)
    if built:
        # As before: nothing is sent unless the build and presign both succeeded.
        try:
            errors.extend(_send(schedule, definition, url, delivery=delivery))
        except Exception as exc:
            errors.append(f"send:{type(exc).__name__}")
    delivered = not errors
    with transaction.atomic():
        delivery.status = ReportDelivery.Status.SENT if delivered else ReportDelivery.Status.FAILED
        delivery.error = "; ".join(errors)[:2000]
        delivery.save(update_fields=["status", "error"])
        audit.record(actor, "report_schedule.delivered" if delivered else "report_schedule.failed",
                     makerspace=makerspace, target=schedule,
                     meta={"schedule_id": schedule.pk, "delivery_id": delivery.pk})
    return delivery


def _send(schedule, definition, url, delivery=None):
    """Keep external email; selected staff use envelopes and rooms get navigation."""
    from .notifications_p2 import staff_link
    makerspace = schedule.makerspace
    navigation = staff_link(makerspace, "reports")
    title = definition.title or definition.key
    hours = max(settings.REPORT_DELIVERY_URL_TTL_SECONDS // 3600, 1)
    # Addressed by mailbox or room, not by account: the makerspace default language.
    with override_for(makerspace=makerspace):
        text = gettext("Scheduled report '{title}' for {name} ({format}) is ready. "
                       "Download (link valid about {hours}h): {url}").format(
            title=title, name=makerspace.name, format=schedule.format.upper(), hours=hours, url=url)
        room_text = gettext("Scheduled report is ready. Sign in to the staff console: {link}").format(link=navigation)
        subject = gettext("[{name}] Scheduled report: {title}").format(name=makerspace.name, title=title)
    errors = []
    if schedule.destination_id:
        ok, error = deliver_text_to_destination(
            makerspace, schedule.destination,
            text=room_text,
            feature=NOTIFICATION_FEATURE,
            event=NOTIFICATION_EVENT, reference=f"report-schedule-{schedule.pk}",
            payload={"schedule_id": schedule.pk, "report_key": definition.key},
        )
        if not ok:
            errors.append(f"{schedule.destination.channel}:{error}")
    from .notifications_p2_reports import emailed_by_envelope
    # A selected staff member keeps the existing signed-link email unless their own
    # report envelope already emails them (navigation only), so nobody gets two.
    personal = emailed_by_envelope(delivery, definition) if delivery is not None else set()
    emails = [email for email in recipient_emails(schedule, definition) if email.strip().casefold() not in personal]
    for email in emails:
        try:
            log = dispatch_email(
                makerspace=makerspace, to_email=email,
                subject=subject, text_body=text,
                stream="reports", event=NOTIFICATION_EVENT, audience="staff", sync=True,
            )
        except Exception as exc:  # noqa: BLE001 - SMTP/fence failures are per-recipient facts
            errors.append(f"email:{type(exc).__name__}")
            continue
        if not accepted(log):  # a mail held for quiet hours is waiting, not failed
            # SKIPPED means the `email` module is off for this makerspace; that leg did
            # not deliver, and the row must say so rather than count a silent skip as sent.
            errors.append(f"email:{log.status}")
    if not schedule.destination_id and not emails and not personal:
        errors.append("no_recipients")
    return errors
