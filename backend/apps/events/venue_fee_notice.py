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


def notify_blocked(row):
    space, event, payer_id = row.makerspace, row.event, row.payer_id
    with override_for(makerspace=space):
        emit_notification(
            space, level="warning", event="events.venue_fee_blocked",
            title=gettext("A venue fee could not be charged"),
            body=gettext("The venue fee for %(event)s was not raised and is no longer tried automatically. "
                         "Open the event's ticketing page to repair it.") % {"event": event.title},
            url_path=local_link(space, "admin", f"events?event={event.pk}&eventTab=tickets"),
            readers=lambda user: _may_handle(user, space.pk, payer_id), family="events",
        )
