"""The sender's notice that their ticket offer was accepted (screens-05-r2 F3).

It names nobody: who took the ticket is not repeated in a stored message. The live check re-reads the
transfer: it must still be an accepted one sent by this person, in a servable space with events on.
"""
from django.utils.translation import gettext

from apps.integrations.fanout_jobs import deferred_fanout
from apps.integrations.notification_links import local_link
from apps.integrations.notification_outbox import emit

SOURCE = "events.ticket_transfer_accepted"
EVENT = "ticket_transfer_accepted"


@deferred_fanout()
def transfer_accepted_notice(transfer):
    from apps.integrations.recipients_owners import eligible_owner
    event = transfer.registration.event
    if transfer.status != "accepted" or not eligible_owner(event.makerspace, transfer.from_member_id):
        return None
    values = {"title": event.title}
    return emit(makerspace=event.makerspace, recipient=transfer.from_member, feature="events", stream="events",
                event=EVENT, audience="requester", dedup_key=f"ev:transfer:{transfer.pk}:{EVENT}",
                source_kind=SOURCE, source_id=str(transfer.pk), revision=transfer.status, subject=event,
                context={"transfer_id": transfer.pk},
                rendered={"subject": gettext("Your ticket for %(title)s was accepted") % values,
                          "text": gettext("The person you offered your ticket for %(title)s to has accepted it. "
                                          "The place is theirs now, and your own ticket and check-in code no longer "
                                          "work.") % values,
                          "html": "", "link": local_link(event.makerspace, "member", f"events/{event.public_token}")})


def eligible(envelope):
    from apps.makerspaces.platform import module_enabled
    from apps.makerspaces.servability import is_servable
    from .models import EventTicketTransfer
    row = EventTicketTransfer.objects.select_related("makerspace").filter(pk=envelope.context.get("transfer_id")).first()
    return bool(row and str(row.pk) == str(envelope.source_id) and row.status == "accepted"
                and row.from_member_id == envelope.recipient_id and row.makerspace_id == envelope.makerspace_id
                and envelope.audience == "requester" and is_servable(row.makerspace)
                and module_enabled(row.makerspace, "events"))


def register():
    from apps.integrations.notification_sources import NotificationSource, register_source
    register_source(SOURCE, NotificationSource(eligible))
