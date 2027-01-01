"""The mail that carries a scheduled report's download link, and what the delivery row says about it.

The link is made in ``prepare``, when the mail leaves: a link made when the report ran would end during
quiet hours. ``ReportDelivery`` says "waiting" until every mail has an answer (decisions 2235, 2257); the
mail outbox reports each answer through ``finished``.
"""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace_rows, lock_makerspaces
from apps.makerspaces.local_time import to_local
from apps.operations.cloud_jobs import bounded
from apps.operations.sweep_isolation import keep_going
from apps.tenant_migration.gate_runtime import fanout_tenant_write
from config.locale_resolution import override_for

from .models_report_schedules import ReportDelivery
from .report_registry import REPORT_REGISTRY

SOURCE = "operations.report_delivery"
# A mail with no answer after this long is given up, so its file does not stay for ever.
WAIT_LIMIT = timedelta(days=7)
INTERRUPTED = "interrupted"
Status = ReportDelivery.Status


def _title(schedule):
    definition = REPORT_REGISTRY.get(schedule.report_key)
    return (definition.title if definition else "") or schedule.report_key


def stored_mail(schedule):
    """Subject and text for the outbox row. The link is a key to the file, so the stored text has none."""
    space = schedule.makerspace
    # Addressed by mailbox or room, not by account: the makerspace default language.
    with override_for(makerspace=space):
        return {
            "subject": gettext("[{name}] Scheduled report: {title}").format(name=space.name, title=_title(schedule)),
            "text_body": gettext("Scheduled report '{title}' for {name} ({format}) is ready. The download link is "
                                 "added when this email leaves.").format(
                title=_title(schedule), name=space.name, format=schedule.format.upper()),
        }


def prepare(log):
    """Runs at every send and retry: the schedule, its creator and this address must still be entitled."""
    from apps.integrations.delivery_content import render

    from .report_delivery_storage import signed_download_url
    from .report_schedule_reach import reach_matches
    from .report_schedule_rules import recipient_emails
    from .report_schedule_services import _skip_reason
    delivery = ReportDelivery.objects.select_related("schedule__makerspace", "schedule__created_by").filter(
        pk=log.source_id, schedule__makerspace_id=log.makerspace_id).exclude(object_key="").first()
    if delivery is None:
        return False
    schedule = delivery.schedule
    definition = REPORT_REGISTRY.get(schedule.report_key)
    if not schedule.is_active or _skip_reason(schedule, definition):
        return False
    if not reach_matches(schedule.created_by, delivery, definition):  # the file was built with their reach
        return False
    if log.to_email.strip().casefold() not in {
            email.strip().casefold() for email in recipient_emails(schedule, definition)}:
        return False
    now = timezone.now()
    ends = now + timedelta(seconds=settings.REPORT_DELIVERY_URL_TTL_SECONDS)
    # The file must live as long as the newest link to it.
    _keep_file_until(delivery.pk, log.makerspace_id, ends)
    with override_for(makerspace=schedule.makerspace):
        text = gettext("Scheduled report '{title}' for {name} ({format}) is ready. "
                       "Download (link valid about {hours}h): {url}").format(
            title=_title(schedule), name=schedule.makerspace.name, format=schedule.format.upper(),
            hours=max(settings.REPORT_DELIVERY_URL_TTL_SECONDS // 3600, 1),
            url=signed_download_url(delivery.object_key, to_local(schedule.makerspace, delivery.created_at).date()))
    render(log, subject=log.subject, text_body=text)
    return True


@transaction.atomic
def _keep_file_until(pk, space_id, ends):
    """A space that takes no writes now refuses here, before any link is made: the mail stays in the outbox."""
    lock_makerspaces((space_id,), role="write", serialize=True, pii_tenants=())
    ReportDelivery.objects.filter(pk=pk, expires_at__lt=ends).update(expires_at=ends)


def lock_delivery(pk, space_id):
    """Both writers of a delivery's status hold this row first: space, then delivery. Mail logs are only read."""
    return ReportDelivery.objects.select_for_update(of=("self",)).select_related("schedule__makerspace").filter(
        pk=pk, schedule__makerspace_id=space_id).first()


def settle(delivery, errors, *, actor=None, final=False):
    """Write what is known now; the audit row comes with the final answer (`final` = the run
    itself, whose row still says "interrupted"). Call inside a transaction."""
    from apps.integrations.models_email import EmailLog
    # Held to commit: a mail that answers after this read waits here, then settles the row again.
    lock_delivery(delivery.pk, delivery.schedule.makerspace_id)
    logs = list(EmailLog.objects.filter(
        source_kind=SOURCE, source_id=delivery.pk, makerspace_id=delivery.schedule.makerspace_id,
    ).values_list("status", flat=True))
    if logs:
        answers = {f"email:{status}" for status in (EmailLog.Status.FAILED, EmailLog.Status.SKIPPED)}
        errors = [error for error in errors if error not in answers]
        errors += [f"email:{status}" for status in logs if f"email:{status}" in answers]
    waiting = any(status in (EmailLog.Status.PENDING, EmailLog.Status.SENDING) for status in logs)
    before = delivery.status
    delivery.status = Status.WAITING if waiting else Status.FAILED if errors else Status.SENT
    delivery.error = "; ".join(errors)[:2000]
    delivery.save(update_fields=["status", "error"])
    if not waiting and (final or before != delivery.status):
        record_answer(delivery, actor)
    return delivery


def record_answer(delivery, actor=None):
    schedule = delivery.schedule
    audit.record(actor, "report_schedule.delivered" if delivery.status == Status.SENT else "report_schedule.failed",
                 makerspace=schedule.makerspace, target=schedule,
                 meta={"schedule_id": schedule.pk, "delivery_id": delivery.pk})


@transaction.atomic
def finished(log):
    """One mail has its answer, also a later retry. While the run itself still sends, the run settles the row."""
    lock_makerspaces((log.makerspace_id,), role="write")
    # Tested after the lock: a query that filtered on it would pass the row by while the run still writes it.
    delivery = lock_delivery(log.source_id, log.makerspace_id)
    if delivery is not None and delivery.error != INTERRUPTED:
        settle(delivery, [error for error in delivery.error.split("; ") if error])


def give_up(delivery):
    """The file is about to go, so a mail that still waits can no longer carry a link. When every mail already
    has its answer, the row says that instead: a read-only space reaches this step, not the settling one."""
    from apps.integrations.models_email import EmailLog
    space_id = delivery.schedule.makerspace_id
    list(lock_makerspace_rows((space_id,), role="write", no_key=True, archived_cleanup=(space_id,)))
    delivery = ReportDelivery.objects.select_for_update(of=("self",)).select_related("schedule__makerspace").filter(
        pk=delivery.pk).first()
    if delivery is not None and delivery.status == Status.WAITING:
        answers = list(EmailLog.objects.filter(
            source_kind=SOURCE, source_id=delivery.pk, makerspace_id=space_id).values_list("status", flat=True))
        if answers and not {EmailLog.Status.PENDING, EmailLog.Status.SENDING}.intersection(answers):
            settle(delivery, [error for error in delivery.error.split("; ") if error])
            return
        delivery.status = Status.FAILED
        delivery.error = "; ".join(filter(None, [delivery.error, "email:not_sent"]))[:2000]
        delivery.save(update_fields=["status", "error"])
        record_answer(delivery)


def settle_waiting_deliveries():
    """Record the answers of rows left "waiting" although no mail of theirs is still open. Sends nothing."""
    from apps.integrations.models_email import EmailLog
    logs = EmailLog.objects.filter(source_kind=SOURCE, source_id=OuterRef("pk"))
    unanswered = logs.filter(status__in=(EmailLog.Status.PENDING, EmailLog.Status.SENDING))
    # A row whose logs are gone is left to `give_up`: nothing says whether its mail left.
    rows = ReportDelivery.objects.filter(Exists(logs), ~Exists(unanswered), status=Status.WAITING).select_related(
        "schedule").order_by("pk")
    counts = {"skipped": 0}
    for delivery in bounded.page(rows, "report-waiting-answers"):
        space_id = delivery.schedule.makerspace_id
        with keep_going("report_delivery_answers", delivery_id=delivery.pk), fanout_tenant_write(
            space_id, operation="report_schedule", counts=counts,
        ) as admitted:
            if admitted:
                _settle_waiting(delivery.pk, space_id)


@transaction.atomic
def _settle_waiting(pk, space_id):
    list(lock_makerspace_rows((space_id,), role="write", no_key=True, archived_cleanup=(space_id,)))
    delivery = lock_delivery(pk, space_id)
    if delivery is not None and delivery.status == Status.WAITING:
        settle(delivery, [error for error in delivery.error.split("; ") if error])


def register():
    from apps.integrations.delivery_sources import DeliverySource, register as register_source
    register_source(SOURCE, DeliverySource(prepare, finished, digestible=False))
