"""Staff notices for event collaboration (persona-fx-events F13).

An invitation to co-host, its answer, a partner leaving and the host removing a partner each tell the
event managers of the space on the OTHER side: invite and removal go to the partner space, accept,
decline and leave go to the host. Recipients are the receiving space's `manage_events` holders (the
shared staff resolution, with its selections, mutes and live re-check at every send).

The copy names the event title and the other space only. It never carries a roster, a registration
or a person: a partner never sees the host's roster (concealment), and the host learns nothing about
the partner's members from a notice. Same shape as `feedback_notices`: one personal source through
the shared outbox, emitted after the command committed under a fresh read admission for the event.

A series collaboration (how co-hosted courses run; occurrences inherit it) uses the same source and copy
with the SERIES as the subject: its context carries `series_id` instead of `event_id` (r2 F7).
"""

from contextlib import contextmanager

from django.utils.translation import gettext, gettext_noop

from apps.integrations.fanout_jobs import deferred_fanout
from apps.integrations.notification_links import local_link
from apps.integrations.notification_outbox import emit
from apps.tenant_migration.gate_runtime import http_boundary_tenant_write
from apps.tenant_rls.context import tenant_context

SOURCE = "events.collaboration"
INVITED, ACCEPTED, DECLINED, REMOVED, LEFT = (
    "collaboration_invited", "collaboration_accepted", "collaboration_declined",
    "collaboration_removed", "collaboration_left",
)
EVENTS = (INVITED, ACCEPTED, DECLINED, REMOVED, LEFT)
# Who hears: the partner for these, the host for the rest.
TO_PARTNER = frozenset({INVITED, REMOVED})
COPY = {
    INVITED: (gettext_noop("%(space)s invited you to co-host %(title)s"),
              gettext_noop("%(space)s invited your makerspace to co-host %(title)s. Accept it under Events to let "
                           "your members register.")),
    ACCEPTED: (gettext_noop("%(space)s accepted your invitation for %(title)s"),
               gettext_noop("%(space)s accepted your invitation to co-host %(title)s. Its members can now register.")),
    DECLINED: (gettext_noop("%(space)s declined your invitation for %(title)s"),
               gettext_noop("%(space)s declined your invitation to co-host %(title)s.")),
    REMOVED: (gettext_noop("%(space)s removed you from %(title)s"),
              gettext_noop("%(space)s removed your makerspace as a partner of %(title)s. Your members can no longer "
                           "register through the partnership.")),
    LEFT: (gettext_noop("%(space)s stopped co-hosting %(title)s"),
           gettext_noop("%(space)s stopped collaborating on %(title)s. Its members can no longer register through "
                        "the partnership.")),
}


def _copy(event_name, title, other, space, tab):
    """Rendered later, in the recipient's language; binds only names, never ids of people."""
    subject, text = COPY[event_name]
    values = {"space": other, "title": title}
    return lambda: {"subject": gettext(subject) % values, "text": gettext(text) % values,
                    "html": "", "link": local_link(space, "admin", tab)}


def _admit(target, function):
    # The worker entry and the request path share the lifecycle notices' fresh read admission.
    from .notifications import _admit_lifecycle
    return _admit_lifecycle(target, function)


@contextmanager
def _writing_to(space, host):
    """The notice belongs to the receiving space, which the host's admission does not cover before it accepted."""
    from apps.encryption.events_admission import current_grant
    from .runtime_admission import declare_private_scope
    with tenant_context({host.pk, space.pk}, label="events.collaboration_notice"), http_boundary_tenant_write(space.pk):
        grant = current_grant()
        if grant is not None:
            declare_private_scope(grant.events, grant.tenants | {space.pk}, grant.accounts)
        yield


def _is_series(subject):
    from .models import EventSeries
    return isinstance(subject, EventSeries)


@deferred_fanout(admit=_admit)
def send_collaboration_notice(event, event_name, partner_id, collaboration_id, revision):
    """`event` is the Event, or the EventSeries for a series collaboration."""
    from apps.accounts.models import User
    from apps.integrations.staff_notifications import staff_user_ids_for_feature
    from apps.makerspaces.models import Makerspace

    partner = Makerspace.objects.filter(pk=partner_id).first()
    if event_name not in EVENTS or partner is None:
        return
    series = _is_series(event)
    host = event.makerspace
    space, other = (partner, host) if event_name in TO_PARTNER else (host, partner)
    tab = "events" if event_name in TO_PARTNER or series else f"events?event={event.pk}"
    rendered = _copy(event_name, event.title, other.name, space, tab)
    key, kind = (f"series-{collaboration_id}", "series_id") if series else (collaboration_id, "event_id")
    with _writing_to(space, host):
        ids = staff_user_ids_for_feature(space, "events", event=event_name)
        for user in User.objects.filter(pk__in=ids).order_by("pk"):
            emit(makerspace=space, recipient=user, feature="events", stream="events", event=event_name,
                 audience="staff", dedup_key=f"ev:{SOURCE}:{key}:{event_name}:{revision}:{user.pk}",
                 source_kind=SOURCE, source_id=str(collaboration_id), revision=revision, subject=event,
                 context={kind: event.pk, "collaboration_id": collaboration_id, "notice": event_name},
                 rendered=rendered)


def collaboration_notice(event, event_name, *, partner_id, collaboration_id, stamp=""):
    """Call after the command committed (decision 583). A notice failure never fails the command."""
    import logging
    revision = f"{collaboration_id}:{stamp}"[:64]
    try:
        _admit(event, lambda: send_collaboration_notice(event, event_name, partner_id, collaboration_id, revision))
    except Exception:
        logging.getLogger(__name__).warning("event_collaboration_notice_failed", extra={
            "event_id": event.pk, "notice": event_name})


def notify_invited(event, collaborators):
    """r2 F6: partners invited as an event (or series) is created hear of it once the create commits, with the
    replace route's envelope and dedup key: one `collaboration_invited` per invited partner."""
    from django.db import transaction
    rows = [(row.pk, row.makerspace_id) for row in collaborators if row.status == "invited"]
    transaction.on_commit(lambda: [collaboration_notice(event, INVITED, partner_id=partner_id, collaboration_id=pk)
                                   for pk, partner_id in rows])
    return collaborators


def eligible(envelope):
    """Live check at every send: the receiving space still runs events, an invitation is still open."""
    from apps.makerspaces.platform import module_enabled
    from apps.makerspaces.servability import is_servable
    from .models import EventCollaborator
    space = envelope.makerspace
    if (envelope.audience != "staff" or envelope.event not in EVENTS
            or envelope.context.get("notice") != envelope.event
            or str(envelope.context.get("collaboration_id")) != str(envelope.source_id)
            or not is_servable(space) or not module_enabled(space, "events")):
        return False
    if envelope.event == INVITED and "series_id" in envelope.context:
        from .models import EventSeriesCollaborator
        return EventSeriesCollaborator.objects.filter(
            pk=envelope.context["collaboration_id"], makerspace_id=space.pk,
            series_id=envelope.context.get("series_id"), status=EventSeriesCollaborator.Status.INVITED,
        ).exists()
    if envelope.event == INVITED:
        return EventCollaborator.objects.filter(
            pk=envelope.context["collaboration_id"], makerspace_id=space.pk,
            event_id=envelope.context.get("event_id"), status=EventCollaborator.Status.INVITED,
        ).exists()
    return True


def register():
    from apps.integrations.notification_sources import NotificationSource, register_source
    register_source(SOURCE, NotificationSource(eligible))
