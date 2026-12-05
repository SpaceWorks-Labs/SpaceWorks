"""Durable platform mail addressed by immutable change receipt and account identity.

No mailbox or body is copied into queue arguments. Registered source predicates must
recheck the current mailbox and the narrowly defined delivery purpose on every retry.
"""
from django.db import transaction
from .dispatch_outbox import _create_email_log, _enqueue
from .models_email import EmailLog

# The canonical keyless-platform-row redaction (decrypt_scoped_pii global verify and
# redact_platform_email_logs both require exactly this sentinel for makerspace-less logs).
PLATFORM_SUBJECT = "Platform email"


def queue(receipt, user, *, source_kind, event, stream="account"):
    # The receipt lock serializes repeated producers even without a source uniqueness
    # constraint on the general-purpose EmailLog table.
    with transaction.atomic():
        type(receipt).objects.select_for_update().get(pk=receipt.pk)
        existing = EmailLog.objects.filter(source_kind=source_kind, source_id=str(receipt.pk), recipient_id=user.pk).first()
        if existing is not None:
            return existing
        row = _create_email_log(makerspace=None, recipient_id=user.pk, to_email="", subject=PLATFORM_SUBJECT,
            text_body="", html_body="", stream=stream, event=event, audience="user", connection_kind="platform",
            source_kind=source_kind, source_id=str(receipt.pk), source_metadata={"receipt_id": receipt.pk})
        transaction.on_commit(lambda: _enqueue(row.pk), robust=True)
        return row
