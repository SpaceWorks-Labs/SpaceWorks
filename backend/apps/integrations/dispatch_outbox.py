from django.utils.translation import gettext
import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.lock_order import enter_pii_fence, lock_makerspaces
from apps.integrations.models import DailyEmailCounter, EmailLog
from apps.integrations.smtp_validation import sanitize_email_error
from apps.makerspaces import limits
from apps.transaction_guards import in_domain_transaction
from .dispatch_policy import email_module_blocks
from .delivery_sources import DeliverySource, register

logger = logging.getLogger(__name__)


DISABLED_EMAIL_REASONS = frozenset({
    "Email is disabled for this makerspace.", "notification_source_disabled",
})
DAILY_QUOTA_REASON = "Daily email limit reached for this space."


def email_skip_reason(makerspace, address, *, user_id=None, feature="", stream="", event=""):
    from .email_preferences import blocked_reason
    from apps.notifications.preferences import STREAM_FEATURES, personal_enabled
    reason = blocked_reason(makerspace, address, user_id=user_id, feature=feature, stream=stream, event=event)
    # A disabled source must not disguise a permanent opt-out as recoverable.
    if reason == "notification_source_disabled" and makerspace is not None and user_id and not personal_enabled(
        makerspace, user_id, feature or STREAM_FEATURES.get(stream, stream), "email", stream=stream, event=event,
    ):
        return "email_member_opted_out"
    return reason or (
        "Email is disabled for this makerspace." if email_module_blocks(makerspace, stream, event) else ""
    )


def _create_email_log(*, held_intent=None, quota_refusal="", **values):
    """Insert, or admit the original redacted intent without duplicating it."""
    from apps.encryption.write_fence import assert_mapped_write_allowed
    with transaction.atomic():
        makerspace = values.get("makerspace")
        makerspace_id = None if makerspace is None else makerspace.pk
        enter_pii_fence((makerspace_id,))
        assert_mapped_write_allowed(makerspace_id)
        lock_makerspaces((makerspace_id,), role="write", pii_tenants=())
        if quota_refusal and values.get("source_kind") != "events.ticket_claim":
            values["source_metadata"] = {**values["source_metadata"], "quota_refusal": quota_refusal}
            values["email_retryable"] = False
        if values.get("source_kind") == "events.ticket_claim" and values.get("status") != EmailLog.Status.SKIPPED:
            reserved = values.get("status", EmailLog.Status.PENDING) == EmailLog.Status.PENDING
            values["source_metadata"] = {**values["source_metadata"], "quota_admission": "reserved" if reserved else "held"}
            if reserved:
                values["source_metadata"]["quota_month"] = timezone.now().date().replace(day=1).isoformat()
        if held_intent is None:
            return EmailLog.objects.create(**values)
        values.setdefault("status", EmailLog.Status.PENDING)
        values.setdefault("error", "")
        values.setdefault("provider_source", "")
        if values["status"] == EmailLog.Status.PENDING:
            values["source_metadata"] = {**values["source_metadata"], "quota_admission": "reserved",
                "quota_month": timezone.now().date().replace(day=1).isoformat()}
        for field, value in values.items():
            setattr(held_intent, field, value)
        held_intent.save(update_fields=[*values, "updated_at"])
        return held_intent


def _create_platform_counted(makerspace, values):
    """The same space lock serializes platform quota checking and reservation."""
    from apps.managed_hosting import platform_limits
    with transaction.atomic():
        enter_pii_fence((makerspace.pk,))
        lock_makerspaces((makerspace.pk,), role="write", serialize=True, for_pii=True)
        makerspace = type(makerspace).objects.get(pk=makerspace.pk)
        refusal = platform_limits.channel_refusal(makerspace, "email")
        if refusal:
            # Held intents stay recoverable; an unchanged limit must refuse again.
            status = EmailLog.Status.FAILED if values.get("held_intent") else EmailLog.Status.SKIPPED
            return _create_email_log(**values, status=status, error=refusal)
        return _create_email_log(**values, provider_source="platform")


def _reserve_email(values):
    """Canonical credential-path and quota admission for new and resumed mail."""
    from apps.encryption.write_fence import assert_mapped_write_allowed
    from apps.managed_hosting import platform_limits
    from apps.managed_hosting.enforcement import monthly_refusal, _month_start
    from apps.managed_hosting.platform_switch import platform_allowed
    makerspace = values["makerspace"]
    if makerspace is None or values["connection_kind"] != "makerspace":
        return _create_email_log(**values)
    with transaction.atomic():
        enter_pii_fence((makerspace.pk,))
        assert_mapped_write_allowed(makerspace.pk)
        lock_makerspaces((makerspace.pk,), role="write", serialize=True, for_pii=True)
        makerspace = type(makerspace).objects.get(pk=makerspace.pk)
        values = {**values, "makerspace": makerspace}
        platform_path = not platform_limits.uses_own_email(makerspace)
        held = values.get("held_intent") or values.get("source_kind") == "events.ticket_claim"
        if platform_path and not platform_allowed(makerspace, "email"):
            return _create_email_log(**values, status=EmailLog.Status.FAILED if held else EmailLog.Status.SKIPPED,
                                     error="platform_email_disabled")
        # Unadmitted recoverable intents have never reserved a slot. Exclude
        # them from the canonical month's usage, then reserve this one attempt.
        month = _month_start()
        intents = EmailLog.objects.filter(makerspace=makerspace, source_kind="events.ticket_claim")
        unreserved = intents.filter(source_metadata__quota_admission="held", created_at__gte=month).count()
        older = intents.filter(created_at__lt=month, source_metadata__quota_month=month.date().isoformat())
        # A long pause keeps the original intent date. Its new reservation still
        # consumes this month's allowance, for new mail as well as later resumes.
        monthly_extra = older.exclude(status=EmailLog.Status.SKIPPED).count()
        from django.db.models import Q
        platform_extra = intents.filter(created_at__lt=month, provider_source="platform").filter(
            Q(source_metadata__quota_month=month.date().isoformat()) |
            Q(source_metadata__platform_quota_month=month.date().isoformat())).exclude(
            status__in=(EmailLog.Status.FAILED, EmailLog.Status.SKIPPED)).count()
        refusal = monthly_refusal(makerspace, "email_monthly", adding=1 - unreserved + monthly_extra)
        if refusal:
            return _create_email_log(**values, status=EmailLog.Status.FAILED, error=refusal,
                                     quota_refusal="email_monthly_limit_reached")
        if platform_path:
            refusal = platform_limits.platform_refusal(makerspace, "platform_email_monthly", adding=1 + platform_extra)
            if refusal:
                platform_limits.note_reached(makerspace, "platform_email_monthly")
                return _create_email_log(**values, status=EmailLog.Status.FAILED if held else EmailLog.Status.SKIPPED,
                                         error=refusal, quota_refusal="platform_email_monthly_limit_reached")
        try:
            limit = limits.resource_limit(makerspace, "email")
        except (ValueError, TypeError):
            # A malformed override (settable via /control/) makes the lookup raise; fail
            # open like reserve_notification_quota rather than refuse or drop the mail.
            logger.exception("daily_email_limit_check_failed", extra={"makerspace_id": makerspace.pk})
            limit = None
        if limit is not None:
            from apps.makerspaces.local_time import to_local
            local_day = to_local(makerspace, timezone.now()).date()
            counter = DailyEmailCounter.objects.select_for_update().filter(
                makerspace=makerspace, day=local_day).first()
            if (counter.count if counter else 0) >= limit:
                return _create_email_log(**values, status=EmailLog.Status.FAILED, error=DAILY_QUOTA_REASON,
                                         quota_refusal="email_daily_limit_reached")
            if counter is None:
                counter = DailyEmailCounter.objects.create(makerspace=makerspace, day=local_day)
            counter.count += 1
            counter.save(update_fields=["count"])
        return _create_email_log(**values, **({"provider_source": "platform"} if platform_path else {}))


def dispatch_email(
    *,
    to_email,
    subject,
    text_body,
    html_body="",
    makerspace=None,
    stream="",
    event="",
    audience="",
    connection="makerspace",
    persist_body=True,
    sync=False,
    recipient_id=None,
    feature="",
    source_kind="",
    source_id=None,
    source_metadata=None,
    recoverable=False,
    reserve_only=False,
):
    from apps.integrations.dispatch import _deliver

    platform_minimized = settings.PII_ENCRYPTION_ENABLED and makerspace is None
    if platform_minimized:
        # Keyless platform mail is deliberately transient: it cannot be queued or retried.
        sync = True
        persist_body = False
        stream, event, audience = "platform", "platform_email", "system"
    if not persist_body and not sync:
        raise ValueError("persist_body=False requires sync=True")
    if recoverable and (persist_body or not sync or source_kind != "events.ticket_claim"):
        raise ValueError("Recoverable transient mail requires a registered claim source")

    if reserve_only and (persist_body or not source_kind):
        raise ValueError("A reserved email is written again by its registered source")

    # persist_body=False keeps the rendered body OUT of the stored row (e.g. password
    # reset emails embed a live recovery token in the body - persisting it would leave a
    # usable token in the DB + Django admin until expiry). We still deliver the real body:
    # it's set on the in-memory instance below and _deliver never re-saves the body fields.
    log_values = dict(
        makerspace=makerspace,
        to_email="" if platform_minimized else to_email,
        subject=gettext("Platform email") if platform_minimized else subject,
        text_body=text_body if persist_body else "",
        html_body=html_body if persist_body else "",
        stream=stream,
        event=event,
        audience=audience,
        connection_kind=connection,
        recipient_id=recipient_id,
        feature=feature,
        source_kind=source_kind, source_id=source_id, source_metadata=source_metadata or {},
    )
    reason = email_skip_reason(makerspace, to_email, user_id=recipient_id,
                               feature=feature, stream=stream, event=event)
    if recoverable:
        from apps.makerspaces.servability import is_servable
        if makerspace is not None and not is_servable(makerspace) and not reason:
            # Persist inside settlement; callbacks inherit no settlement permit.
            # Ordinary outbox recovery retries this redacted source after unblock.
            log_values["source_metadata"] = {**log_values["source_metadata"], "quota_admission": "held"}
            return _create_email_log(**log_values, status=EmailLog.Status.FAILED, error="space_suspended")
    from .document_email_dispatch import reserve_document_log
    from .notification_builtin import reserve_email_log
    handled, log = reserve_email_log(log_values, reason=reason)
    if not handled:
        handled, log = reserve_document_log(log_values, reason=reason)
    if not handled:
        if reason:
            return _create_email_log(**log_values, status=EmailLog.Status.SKIPPED, error=reason)
        log = _reserve_email(log_values)
    if log is None or getattr(log, "_deduplicated", False) or log.status in {EmailLog.Status.FAILED, EmailLog.Status.SKIPPED}:
        return log
    if reserve_only:
        return log  # admitted and counted; the caller claims and delivers the row after its commit
    if recoverable:
        # The body is reconstructed by the source, never serialized to a broker
        # or stored. Even eager delivery starts after the domain transaction.
        transaction.on_commit(lambda lid=log.pk: _enqueue(lid), robust=True)
        return log
    if not persist_body:
        # In-memory only - _deliver's save(update_fields=...) excludes the body fields,
        # so the stored row stays redacted while delivery uses the real content.
        log.text_body = text_body
        log.html_body = html_body
        log._timing_ineligible = True
    if platform_minimized:
        log.to_email = to_email
        log.subject = subject
    if persist_body and makerspace is not None:
        from apps.integrations.timing_dispatch import defer_log
        if defer_log(log, kind='email'):
            return log
    from .mail_providers.outbox import enqueue_inline_allowed
    if not enqueue_inline_allowed(sync=sync, persist_body=persist_body):
        return log
    if sync:
        if not persist_body and source_kind != "accounts.security_alert":
            # Secret-bearing mail leaves the request cycle too: sealed payload -> Celery worker (transient_mail).
            from .transient_mail import queue_email
            if queue_email(log, to_email=to_email, subject=subject, text_body=text_body, html_body=html_body):
                return log
        if in_domain_transaction():
            # The provider can take a minute: never while the caller's space or row locks are held.
            transaction.on_commit(lambda: _deliver(log), robust=True)
            return log
        return _deliver(log)
    transaction.on_commit(lambda lid=log.id: _enqueue(lid), robust=True)
    return log


def _enqueue(log_id):
    from .mail_providers.outbox import enqueue_inline_allowed
    if not enqueue_inline_allowed():
        return
    from apps.integrations.tasks import deliver_email_task

    try:
        deliver_email_task.delay(log_id)
    except Exception as exc:
        from apps.encryption.write_fence import assert_mapped_write_allowed

        with transaction.atomic():
            candidate = EmailLog.objects.only("makerspace_id").filter(pk=log_id).first()
            if candidate is not None:
                assert_mapped_write_allowed(candidate.makerspace_id)
                log = EmailLog.objects.select_for_update().filter(pk=log_id).first()
                if log and log.status == EmailLog.Status.PENDING and not (log.error or log.lease_token):
                    log.status = EmailLog.Status.FAILED
                    log.error = sanitize_email_error(exc)
                    log.save(update_fields=["status", "error", "updated_at"])
        logger.error(
            "email_enqueue_failed",
            extra={"email_log_id": log_id, "error_class": type(exc).__name__},
        )


def _prepare_ticket_claim(log):
    from django.apps import apps
    from apps.separability.tombstones import app_is_tombstoned
    if not apps.is_installed("apps.events") or app_is_tombstoned("events"):
        return False
    from apps.events.orders_attendees import prepare_invite
    return prepare_invite(log)


register("events.ticket_claim", DeliverySource(prepare=_prepare_ticket_claim, digestible=False))
from .dispatch_admit import admit_held_email  # noqa: E402,F401  (re-export; defined in dispatch_admit.py)
