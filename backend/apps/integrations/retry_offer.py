"""Whether the delivery screens offer "Retry": the server decides, the screen only shows it.

Mirrors the checks of retry_email_log / retry_delivery that can be read from the row, and writes nothing.
"""
from .delivery_sources import has_retry_content
from .dispatch_admit import quota_refusal_is_terminal
from .mail_providers.outbox import claim_due
from .mail_retry_policy import may_rearm, unresolved_acceptance
from .models import EmailLog
from .smtp_validation import sending_claim_is_stale
from .stale_pending import is_stale


def can_retry(row):
    stopped = is_stale(row) or row.status == "sending" and sending_claim_is_stale(row)
    if row.status != "failed" and not stopped:
        return False
    if not isinstance(row, EmailLog):
        return True
    # A personal delivery has its own retry budget: this button always refuses it.
    if row.source_kind == "notification.envelope" or quota_refusal_is_terminal(row):
        return False
    if unresolved_acceptance(row) or not (claim_due(row) or may_rearm(row)):
        return False
    return has_retry_content(row)


def mark(rows, mail, channel):
    """Add ``can_retry`` to one page of the delivery log. ``mail`` and ``channel`` are the caller's scoped rows."""
    found = {kind: queryset.in_bulk([row["id"] for row in rows if row["kind"] == kind])
             for kind, queryset in (("email", mail), ("channel", channel))}
    for row in rows:
        log = found[row["kind"]].get(row["id"])
        row["can_retry"] = log is not None and can_retry(log)
    return rows
