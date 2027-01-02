"""Tell the issuer once that a finished certificate batch left people out: a number and a link, never a name.

The page the link opens shows whom, with the exact reason only for those who may read it (decision 2408).
"""
from django.db import transaction
from django.utils.translation import gettext, ngettext

from apps.integrations.fanout_jobs import deferred_fanout
from apps.integrations.notification_links import local_link
from apps.integrations.notification_outbox import emit

SOURCE = "events.certificate_batch"
EVENT = "certificate_batch_incomplete"


def _copy(event, batch_id, count):
    return {"subject": gettext("Not all certificates for %(title)s were issued") % {"title": event.title},
            "text": ngettext("%(count)s certificate for %(title)s could not be issued.",
                             "%(count)s certificates for %(title)s could not be issued.",
                             count) % {"count": count, "title": event.title}
                    + " " + gettext("Open the event's certificates to see for whom and to issue again."),
            "html": "", "link": local_link(
                event.makerspace, "admin",
                f"events?event={event.pk}&eventTab=certificates&certificateBatch={batch_id}")}


@deferred_fanout()
def tell_issuer(event, batch_id):
    """Called in the command that completes the batch; a notice that fails never undoes or stops it."""
    from apps.events.notice_admission import run_admitted
    from .models import CertificateIssueBatch

    def send():
        batch = CertificateIssueBatch.objects.select_related("actor").filter(pk=batch_id, event=event).first()
        count = batch.items.filter(state="failed").count() if batch else 0
        if not count or batch.actor is None:
            return
        emit(makerspace=event.makerspace, recipient=batch.actor, feature="events", stream="events", event=EVENT,
             audience="member", dedup_key=f"ev:{SOURCE}:{batch_id}:{batch.actor_id}", source_kind=SOURCE,
             source_id=str(batch_id), revision="1", subject=event,
             context={"event_id": event.pk, "batch_id": batch_id}, rendered=lambda: _copy(event, batch_id, count))
    transaction.on_commit(lambda: run_admitted(event, send), robust=True)


# No job transaction: the send runs at once inside the job, so a failure there retries the job (dedup key).
tell_issuer.__wrapped__.fanout_autonomous = True


def eligible(envelope):
    """Live check at every send: still this issuer's batch, and they may still open its page."""
    from apps.events import event_authority
    from apps.makerspaces.platform import module_enabled
    from apps.makerspaces.servability import is_servable
    from .models import CertificateIssueBatch
    batch = CertificateIssueBatch.objects.select_related("event__makerspace", "actor").filter(
        pk=envelope.context.get("batch_id"), event_id=envelope.context.get("event_id"),
        actor_id=envelope.recipient_id).first()
    if (batch is None or envelope.event != EVENT or envelope.audience != "member"
            or str(batch.pk) != str(envelope.source_id) or batch.event.makerspace_id != envelope.makerspace_id):
        return False
    space = batch.event.makerspace
    return bool(is_servable(space) and module_enabled(space, "events")
                and event_authority.can(batch.actor, batch.event, None))
