"""Shared retry and immutable business-state assertions for document mail tests."""
from datetime import timedelta

from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.dispatch_delivery import _deliver
from apps.integrations.models import EmailLog
from apps.integrations.models_contract import NotificationDelivery
from apps.integrations.notification_delivery import send
from apps.payments.models import Payment, PaymentDocument


def rejected_oserror(message="SMTP unavailable"):
    """An OSError the provider definitely refused (HTTP 429 style).

    A bare OSError may follow remote acceptance, so the canonical-acceptance rule
    holds the delivery instead of retrying it; a retry test needs proven non-acceptance.
    """
    exc = OSError(message)
    exc.status_code = 429
    return exc


def retry_mail(path, envelope):
    if path == "direct":
        return _deliver(EmailLog.objects.filter(event="document_issued").latest("pk"))
    delivery = envelope.deliveries.get(channel="email")
    NotificationDelivery.objects.filter(pk=delivery.pk).update(next_attempt_at=timezone.now() - timedelta(seconds=1))
    send(delivery.pk)
    return EmailLog.objects.filter(event="document_issued").latest("pk")


def _is_document(message, document):
    return any(att[0] == f"{document.number}.pdf" and att[2] == "application/pdf"
               for att in message.attachments)


def document_messages(outbox, document):
    """Mails carrying this document's exact PDF; access-status notices carry none."""
    return [message for message in outbox if _is_document(message, document)]


def document_sends(smtp, document):
    """Provider sends of this document's PDF (the mock records (log, message))."""
    return [call for call in smtp.call_args_list if _is_document(call.args[1], document)]


def access_notices(messages, owner):
    """Exact access-status notices (restrict/deactivate/restore) mailed to the owner."""
    from apps.accounts.authority_notices import SUBJECT
    from django.utils.translation import gettext
    messages = [m.args[1] if hasattr(m, "args") else m for m in messages]
    return [m for m in messages if m.subject == gettext(SUBJECT) and m.to == [owner.email]]


def failure_audit_actions(document):
    """Operation-failure incident audits of the document's makerspace, sorted."""
    return sorted(AuditLog.objects.filter(makerspace_id=document.makerspace_id,
        action__startswith="operations.failure_").values_list("action", flat=True))


FAILURE_INCIDENT = ["operations.failure_alerted", "operations.failure_observed", "operations.failure_opened"]


def document_ledger_snapshot(document):
    return (
        Payment.objects.values("pk", "makerspace_id", "member_id", "amount", "currency", "status").get(pk=document.payment_id),
        PaymentDocument.objects.values("pk", "payment_id", "makerspace_id", "number", "kind", "amount", "currency").get(pk=document.pk),
        list(AuditLog.objects.filter(makerspace_id=document.makerspace_id).exclude(
            action__startswith="notification.").exclude(
            action__startswith="operations.failure_").order_by("pk").values()),
    )


def intent_state(envelope):
    from apps.integrations.document_email_state import decide, envelope_identity
    return decide(**envelope_identity(envelope), event="inspect").intent
