"""At-most-once platform announcement mail (owner decision O5, line-spaces-03-r2).

Each recipient gets a claim row, committed BEFORE the provider call, so a worker that dies after
sending (or a failed state save) cannot make the next sweep send the same mail again. A claim
without ``sent_at`` is treated as in flight: left alone for ``STUCK_AFTER``, then sent once more
(``retried``); a claim that is still stuck after its retry is recorded as ``failed``. Only an
operator's explicit retry of a failed recipient resets a claim.
"""

from datetime import timedelta

from .models import PlatformAnnouncementEmailClaim as Claim

STUCK_AFTER = timedelta(hours=1)
IN_FLIGHT = "claimed"


def _locked_claims(row):
    return {claim.recipient_id: claim for claim in Claim.objects.select_for_update().filter(announcement=row)}


def claim(row, recipients, now, *, reset=False):
    """Inside the announcement's row-locked transaction. Returns the [(user_id, address)] to send now."""
    claims, sends = _locked_claims(row), []
    for user_id, address in recipients.items():
        found = claims.get(int(user_id))
        if not address:
            if found is None:
                Claim.objects.create(announcement=row, recipient_id=int(user_id), claimed_at=now,
                                     sent_at=now, result="skipped")
            continue
        if found is None:
            Claim.objects.create(announcement=row, recipient_id=int(user_id), claimed_at=now)
        elif reset and found.sent_at is not None and found.result == "failed":
            found.claimed_at, found.sent_at, found.result, found.retried = now, None, "", False
            found.save(update_fields=["claimed_at", "sent_at", "result", "retried"])
        else:
            continue  # already claimed: never send twice
        sends.append((user_id, address))
    return sends


def stuck(row, now, addresses):
    """Claims with no send mark for STUCK_AFTER: send once more, then give up as failed."""
    sends = []
    for claim_row in _locked_claims(row).values():
        if claim_row.sent_at is not None or claim_row.claimed_at > now - STUCK_AFTER:
            continue
        address = addresses().get(str(claim_row.recipient_id)) if not claim_row.retried else None
        if address:
            claim_row.claimed_at, claim_row.retried = now, True
            claim_row.save(update_fields=["claimed_at", "retried"])
            sends.append((str(claim_row.recipient_id), address))
        else:
            claim_row.sent_at, claim_row.result = now, "failed"
            claim_row.save(update_fields=["sent_at", "result"])
    return sends


def has_stuck(row, now):
    return Claim.objects.filter(announcement=row, sent_at__isnull=True,
                                claimed_at__lte=now - STUCK_AFTER).exists()


def mark(announcement_id, user_id, result, now):
    """Record one provider outcome (a status, or an outbox log id while it is still pending)."""
    Claim.objects.filter(announcement_id=announcement_id, recipient_id=int(user_id), sent_at__isnull=True).update(
        sent_at=now, result=str(result))


def overlay(row, deliveries):
    """``email_deliveries`` with every claim's current state laid over it."""
    for claim_row in Claim.objects.filter(announcement=row):
        value = claim_row.result if claim_row.sent_at is not None else IN_FLIGHT
        deliveries[str(claim_row.recipient_id)] = int(value) if value.isdigit() else value
    return deliveries


def write_back(row, deliveries):
    """Store outbox outcomes that ``_resolve_pending`` settled back on their claims."""
    for claim_row in Claim.objects.filter(announcement=row, sent_at__isnull=False):
        value = deliveries.get(str(claim_row.recipient_id))
        if isinstance(value, str) and value != IN_FLIGHT and value != claim_row.result:
            Claim.objects.filter(pk=claim_row.pk).update(result=value)
