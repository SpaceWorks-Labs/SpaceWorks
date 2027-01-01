from django.utils.translation import gettext
from apps.integrations.notification_cutover import guarded, sending_allowed
import logging

from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.utils import timezone

from apps.integrations.models import EmailLog
from apps.integrations.smtp_validation import sanitize_email_error
from .delivery_lease import LeaseLost, assert_lease, lease_guarded, lease_save
from .delivery_unexpected import reported

logger = logging.getLogger(__name__)


def _disabled_document_reason(log):
    """Classify switch-off only, using today's owner mailbox before preparation."""
    if not log.makerspace_id or log.event != "document_issued" or not log.recipient_id:
        return ""
    from apps.accounts import rbac
    from .models_contract import NotificationEnvelope
    if log.source_kind in {"notification.direct", "notification.envelope"}:
        if not rbac.scope_notification_policy(NotificationEnvelope.objects.all(), makerspace_id=log.makerspace_id).filter(
                pk=log.source_id, recipient_id=log.recipient_id,
                source_kind="payments.document", event="document_issued").exists():
            return ""
    elif log.source_kind != "payments.document":
        return ""
    from .dispatch_policy import email_module_blocks
    from .notification_catalog_sources import event_live
    if (not email_module_blocks(log.makerspace, log.stream, log.event)
            and event_live(log.makerspace, "payments", log.event)):
        return ""
    from .dispatch_outbox import email_skip_reason
    log.recipient.refresh_from_db()
    return email_skip_reason(log.makerspace, log.recipient.email, user_id=log.recipient_id,
                            feature=log.feature, stream=log.stream, event=log.event)


@guarded()
@lease_guarded
@reported
def _deliver(log):
    if not sending_allowed():
        return log
    if log.status in {EmailLog.Status.SENT, EmailLog.Status.SKIPPED}:
        from .delivery_sources import finished
        finished(log)
        return log

    if log.makerspace_id:
        from apps.tenant_migration.gate_runtime import assert_write_allowed
        from apps.encryption.write_fence import assert_mapped_write_allowed
        # Reuse the task's dedicated boundary lock before opening an application
        # transaction; a second connection can queue behind migration's writer.
        assert_write_allowed(log.makerspace_id)
        with transaction.atomic():
            assert_mapped_write_allowed(log.makerspace_id)

    from .dispatch_outbox import admit_held_email
    if not admit_held_email(log):
        return log
    from .delivery_sources import prepare, finished
    from .delivery_content import content, recipient_address
    from .dispatch_outbox import email_skip_reason
    if log.makerspace_id:
        log.makerspace.refresh_from_db()
    # Other families retain prepare-first behavior. Address refusals after prepare
    # use the source's authorized current address, never a stale queued mailbox.
    # Bootstrap while a legacy pending/sending reservation is still visible,
    # before any early skip can erase that ownership evidence. The intent lock
    # ends here; preparation, PDF rendering and transport remain outside it.
    from .document_email_dispatch import allow_document_attempt
    admitted = allow_document_attempt(log)
    reason = _disabled_document_reason(log) if admitted else "delivery_source_no_longer_eligible"
    if reason:
        log.status, log.error = EmailLog.Status.SKIPPED, reason
        lease_save(log, ["status", "error", "updated_at"])
        finished(log)
        return log
    if not prepare(log):
        log.status, log.error = EmailLog.Status.SKIPPED, 'delivery_source_no_longer_eligible'
        lease_save(log, ['status', 'error', 'updated_at'])
        finished(log)
        return log

    if log.event == 'daily_digest':
        from apps.integrations.reminders_deferred import _allowed
        if not _allowed(log, log.makerspace):
            log.status, log.error = EmailLog.Status.SKIPPED, 'notification_disabled_before_release'
            lease_save(log, ['status', 'error', 'updated_at'])
            finished(log)
            return log

    from apps.encryption.write_fence import assert_mapped_write_allowed

    with transaction.atomic():
        assert_mapped_write_allowed(log.makerspace_id)

    # Re-checked at delivery, not just at dispatch: a queued row can sit in Celery
    # across a module uninstall, and the retry path re-enters here too. Gating only
    # `dispatch_email` would let everything already in flight through.
    from apps.integrations.email_preferences import unsubscribe_headers, with_unsubscribe_footer
    if log.makerspace_id:
        log.makerspace.refresh_from_db(fields=["enabled_modules", "enabled_features"])
    reason = email_skip_reason(log.makerspace, recipient_address(log), user_id=log.recipient_id,
                               feature=log.feature, stream=log.stream, event=log.event)
    if reason:
        log.status = EmailLog.Status.SKIPPED
        log.error = reason
        lease_save(log, ["status", "error", "updated_at"])
        finished(log)
        return log

    if log.connection_kind == "makerspace" and log.makerspace_id:
        # Decision 281: no own mail account + platform fallback switched off -> skipped, never sent.
        from apps.managed_hosting.platform_limits import uses_own_email
        from apps.managed_hosting.platform_switch import platform_allowed
        if not uses_own_email(log.makerspace) and not platform_allowed(log.makerspace, "email"):
            log.status, log.error, log.provider_source = EmailLog.Status.SKIPPED, "platform_email_disabled", ""
            lease_save(log, ["status", "error", "provider_source", "updated_at"])
            finished(log)
            return log

    from apps.integrations.timing_dispatch import defer_log
    try:
        from .mail_providers.delivery import delivery_timeout
        from .mail_providers.budget_config import free_profile
        if defer_log(log, kind='email'):
            return log
    except LeaseLost:
        raise
    except Exception as exc:
        log.status, log.error = EmailLog.Status.FAILED, 'delivery_timing_unavailable'
        log.attempts += 1
        lease_save(log, ['status', 'error', 'attempts', 'updated_at'])
        finished(log)
        logger.error('source_delivery_timing_failed', extra={'email_log_id': log.pk, 'error_class': type(exc).__name__})
        return log

    deferred = quota_refused = first_failure = False
    try:
        from apps.integrations.email import (
            makerspace_mail_connection,
            platform_mail_connection,
        )

        if log.connection_kind == "makerspace" and log.makerspace_id:
            connection, from_email = makerspace_mail_connection(log.makerspace)
        else:
            connection, from_email = platform_mail_connection()
        provider_source = getattr(connection, "provider_source", "platform")
        # Connection creation does no transport I/O. Re-admit its current path
        # before rendering/sending, and leave the claim untouched on refusal.
        from .services import readmit_platform_slot
        if not readmit_platform_slot(log, platform_path=provider_source == "platform"):
            quota_refused = True
            return log
        log.provider_source = provider_source
        if free_profile():
            # Connection creation does no remote I/O. Bound the selected transport
            # before the provider is called; full paths retain their old timeout.
            seconds = delivery_timeout()
            if hasattr(connection, "mail_timeout"):
                connection.mail_timeout = seconds
            elif connection is not None:
                connection.timeout = seconds / 2
        rendered = content(log)
        text_body, html_body = with_unsubscribe_footer(log, rendered.text_body, rendered.html_body)
        msg = EmailMultiAlternatives(
            subject=rendered.subject,
            body=text_body,
            from_email=from_email,
            to=[rendered.to_email],
            connection=connection,
            headers=unsubscribe_headers(log),
        )
        if html_body:
            msg.attach_alternative(html_body, "text/html")
        if log.makerspace_id:
            # Parity E-B8: the space's own display name and Reply-To (the organisation's, below, wins for its events).
            from apps.integrations.space_sender import apply as apply_space_sender
            apply_space_sender(log, msg)
            # R2 L2 (X2): a co-hosting organisation's display name and Reply-To only.
            from apps.integrations.org_sender import apply as apply_org_sender
            apply_org_sender(log, msg)
        if rendered.attachments:
            from apps.payments.document_delivery import render_attachment
            from .inline_attachments import InlineAttachment
            from .notification_attachment_sources import AttachmentReference
            from .notification_attachment_sources import render_attachment as render_typed
            for reference in rendered.attachments:
                if isinstance(reference, InlineAttachment):  # release 2 L6 (#169): a calendar invite
                    msg.attach(reference.filename, reference.content, reference.mimetype)
                    continue
                # Typed references (release 2 L3 card PDFs) resolve through the source registry.
                renderer = render_typed if isinstance(reference, AttachmentReference) else render_attachment
                msg.attach(*renderer(reference, makerspace_id=log.makerspace_id, recipient_id=log.recipient_id))
        from .mail_providers.delivery import send
        if log.status == EmailLog.Status.PENDING:  # an inline send has no claim: PENDING must mean "never left"
            log.status = EmailLog.Status.SENDING
            lease_save(log, ["status", "updated_at"])
        assert_lease(log)  # holder check right before the outbound call; no DB lock is held
        log.handed_to_transport = True
        send(log, msg)  # raises unless the transport accepted the message
        # Provider backends may expose an accepted-message ID; SMTP itself does not.
        message_id = getattr(msg, "provider_message_id", "") or getattr(msg, "spaceworks_provider_message_id", "")
        if not message_id:
            message_id = getattr(getattr(msg, "anymail_status", None), "message_id", "")
        if isinstance(message_id, str) and len(message_id) <= 255:
            log.provider_message_id = message_id
    except LeaseLost:
        raise
    except Exception as exc:
        from .mail_providers.budget import BudgetDeferred
        if log.source_kind in {"accounts.security_alert", "accounts.sign_in_link"}:
            from .mail_providers.delivery import definite_nonacceptance
            refused = definite_nonacceptance(exc) or (isinstance(exc, BudgetDeferred)
                and (exc.retry_at is not None or exc.code == "email_tick_budget_exhausted"))
            if log.source_kind == "accounts.sign_in_link":
                from apps.accounts.security_sign_in_link import acceptance_after
                acceptance = acceptance_after(log.source_metadata, refused)
            else:
                acceptance = "definite_nonacceptance" if refused else "unknown"
            log.source_metadata = {**log.source_metadata, "acceptance": acceptance}
            log.email_retryable = False
            lease_save(log, ["source_metadata", "email_retryable", "updated_at"])
        if isinstance(exc, BudgetDeferred):
            from .mail_providers.outbox import defer_delivery
            deferred = True
            return defer_delivery(log, exc)
        from apps.payments.document_delivery import DocumentDeliveryError
        log.status = EmailLog.Status.FAILED
        log.error = str(exc) if isinstance(exc, DocumentDeliveryError) else sanitize_email_error(exc)
        from .delivery_sources import asks_before_repeat
        if asks_before_repeat(log):
            from .mail_providers.delivery import definite_nonacceptance
            from .mail_retry_policy import note_acceptance
            note_acceptance(log, definite_nonacceptance(exc))
            lease_save(log, ["source_metadata", "updated_at"])
        if free_profile():
            from .mail_providers.outbox import failed_delivery
            failed_delivery(log, exc)
        logger.error(
            "email_delivery_failed",
            extra={"email_log_id": log.pk, "error_class": type(exc).__name__},
        )
        # First failure only (attempts is bumped in `finally`, so 0 here is the initial attempt): the staff
        # heads-up is emitted below, after the lease-fenced save proves this worker still owns the row.
        first_failure = log.attempts == 0 and bool(log.makerspace_id)
    else:
        log.status = EmailLog.Status.SENT
        log.error = ""
        log.sent_at = timezone.now()
        log.email_retry_at = None
        config = getattr(connection, "spaceworks_mail_config", None)
        log.provider_name = config.provider if config else ""
        if not log.provider_message_id:
            provider_id = getattr(msg, "spaceworks_provider_message_id", "")
            if not provider_id:
                provider_id = getattr(getattr(msg, "anymail_status", None), "message_id", "")
            log.provider_message_id = provider_id[:200] if isinstance(provider_id, str) else ""
        if log.makerspace_id:
            from .email_preferences import address_hash
            log.provider_recipient_hash = address_hash(log.makerspace_id, rendered.to_email)
    finally:
        if not deferred and not quota_refused:
            log.attempts += 1
        if not quota_refused:
            lease_save(
                log,
                [
                    "provider_source",
                    "provider_message_id",
                    "status",
                    "error",
                    "attempts",
                    "sent_at",
                    "updated_at",
                    "email_retry_at", "email_retryable", "provider_name",
                    "provider_recipient_hash",
                ],
            )
    if first_failure:
        from apps.notifications.emit import emit_notification
        from apps.operations.notifications_p2_alerts import email_failure_intent

        emit_notification(
            log.makerspace,
            level="warning",
            event="email.failed",
            source_intent=email_failure_intent(log),
            title=gettext("Email delivery failed"),
            body=gettext('Email log #{pk} delivery failed.').format(pk=log.pk),
        )
    from .operation_failure_hooks import email as observe_email
    observe_email(log)
    finished(log)
    return log
