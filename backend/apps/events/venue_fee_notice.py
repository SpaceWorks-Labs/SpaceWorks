"""Tell the event-money staff that a venue fee is no longer tried automatically (N1)."""

from django.utils.translation import gettext

from apps.accounts import rbac
from apps.events import unit_scope
from apps.integrations.notification_links import local_link
from apps.notifications.emit import emit_notification
from config.locale_resolution import override_for


def _may_handle(user, space_id, payer_id):
    """The fee's ticketing page rule: event management, and the payer inside the person's unit."""
    if not rbac.can(user, rbac.Action.MANAGE_EVENTS, space_id):
        return False
    allowed = unit_scope.allowed_ids(user, space_id)
    return allowed is None or payer_id in allowed


def _send(row, event_key, title, text):
    """`title` and `text` are called under the space's language."""
    space, event, payer_id = row.makerspace, row.event, row.payer_id
    with override_for(makerspace=space):
        emit_notification(
            space, level="warning", event=event_key, title=title(), body=text() % {"event": event.title},
            url_path=local_link(space, "admin", f"events?event={event.pk}&eventTab=tickets"),
            readers=lambda user: _may_handle(user, space.pk, payer_id), family="events",
        )


def notify_blocked(row):
    _send(row, "events.venue_fee_blocked", lambda: gettext("A venue fee could not be charged"),
          lambda: gettext("The venue fee for %(event)s was not raised and is no longer tried automatically. "
                          "Open the event's ticketing page to repair it."))


def notify_stopped(row, *, completed):
    """The event is over. A completed event's ticketing page is read-only, so it offers no charge."""
    text = ((lambda: gettext("The venue fee for %(event)s was never raised. The event is marked completed, so the "
                             "app no longer tries and its ticketing page cannot charge it. Collect the amount from "
                             "the organiser yourself."))
            if completed else
            (lambda: gettext("The venue fee for %(event)s was never raised. The event has ended, so the app no "
                             "longer tries. You can still use Charge now on the event's ticketing page.")))
    _send(row, "events.venue_fee_stopped", lambda: gettext("A venue fee was not raised"), text)
