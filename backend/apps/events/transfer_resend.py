"""A ticket offer whose mail was closed unsent gets a new link and goes again.

The offer mail stores no text, so the mail recovery cannot send it (`integrations.stale_pending` closes it as
not sent in time, for example after a pause). The old link reached nobody, so it is replaced, and only the
digest of the new one is stored. Offers that expired or were answered are left alone.
"""
import secrets

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.integrations.models import EmailLog
from apps.operations.notifications_p2 import identity

#: `integrations.stale_pending.NOT_SENT_IN_TIME`: the row never reached a provider.
NOT_SENT = "delivery_not_sent_in_time"


def resend_unsent_offers(space, *, limit=50):
    from .models import EventTicketTransfer
    from .notice_admission import run_admitted

    waiting = EventTicketTransfer.objects.filter(
        makerspace=space, status="pending", expires_at__gt=timezone.now(),
    ).select_related("registration__event__makerspace").order_by("pk")
    done = 0
    for transfer in waiting[:limit]:
        if _closed_unsent(space, transfer):
            done += bool(run_admitted(transfer.registration.event, lambda pk=transfer.pk: _replace(space, pk)))
    return done


def _closed_unsent(space, transfer):
    key = f"p2:{identity(space.pk, 'events.ticket_transfer', transfer.pk, transfer.token_digest[:16], 'ticket_transfer_received')}:u:-"
    last = EmailLog.objects.filter(makerspace=space, source_metadata__p2_direct=key).order_by("-pk").first()
    return last is not None and last.status == "failed" and last.error == NOT_SENT


@transaction.atomic
def _replace(space, transfer_id):
    from .models import EventTicketTransfer
    from .transfers import send_offer, token_digest

    transfer = EventTicketTransfer.objects.select_for_update(of=("self",)).select_related(
        "registration__event__makerspace", "makerspace", "from_member").filter(
        pk=transfer_id, status="pending", expires_at__gt=timezone.now()).first()
    if transfer is None or not _closed_unsent(space, transfer):
        return False
    token = secrets.token_urlsafe(32)
    transfer.token_digest = token_digest(token)
    transfer.save(update_fields=["token_digest"])
    record(None, "event.ticket_transfer_offered", makerspace=space, target=transfer.registration,
           meta={"registration_id": transfer.registration_id, "transfer_id": transfer.pk, "resent": True})
    send_offer(transfer, token)
    return True
