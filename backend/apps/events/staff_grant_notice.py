"""Decision 628(1): revoking an event staff grant queues the mandatory authority-loss notice.

The mandatory half (the affected person's own mail intent and security-purpose notice) is written in the
revoking transaction and renders later, so it never needs a warm PII key. The optional manager summary
creates tenant-encrypted envelopes, so it runs after commit under a fresh admission
(``notice_admission.run_admitted``) and can never fail or undo the revoke.
"""
from django.db import transaction

from apps.accounts import authority_notices as base
from apps.audit import services as audit


@transaction.atomic
def queue_revocation(actor, row, event):
    user, space = row.user, row.makerspace
    receipt = audit.record(actor, "account.authority_notice_queued", makerspace=space, target=user,
        meta={"event": "staff_role_revoked", "recipient_id": user.pk, "subject_id": str(row.pk),
              "revision": f"event-grant:{row.pk}", "organization_id": None})
    from apps.integrations.platform_mail_intents import queue
    queue(receipt, user, source_kind=base.SOURCE, event="staff_role_revoked", stream="accounts")
    from apps.integrations.security_purpose import queue as queue_media
    queue_media(user, receipt, event="staff_role_revoked")

    def summaries():
        from apps.accounts.authority_summary_notices import enqueue
        from .notice_admission import run_admitted
        run_admitted(event, lambda: enqueue(receipt, space))
    transaction.on_commit(summaries, robust=True)
    return receipt
