"""Tell the event-money staff that a venue fee is no longer tried automatically (N1)."""

from django.utils.translation import gettext

from apps.accounts import rbac
from apps.events import unit_scope
from apps.integrations.notification_links import local_link
from apps.notifications.emit import emit_notification
from apps.payments.money import money_text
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


def notify_stopped_many(space, priced):
    """One summary for a backlog: `priced` is `(fee, quote or None)`, newest event first.

    No screen lists unraised venue fees, so it names the newest events and says where to look. It
    goes to the people who may see every payer in it, because its count and total cover them all.
    """
    rows = [row for row, _ in priced]
    payers = {row.payer_id for row in rows}
    totals = {}
    for _row, quote in priced:
        if quote is not None:
            totals[quote.currency] = totals.get(quote.currency, 0) + quote.total
    unpriced = sum(1 for _row, quote in priced if quote is None)

    def may_handle_all(user):
        if not rbac.can(user, rbac.Action.MANAGE_EVENTS, space.pk):
            return False
        allowed = unit_scope.allowed_ids(user, space.pk)
        return allowed is None or payers <= set(allowed)

    with override_for(makerspace=space):
        total = ", ".join(f"{currency} {money_text(amount)}" for currency, amount in sorted(totals.items()))
        if unpriced:
            total = gettext("%(total)s, and %(count)s without a readable price") % {
                "total": total or "0", "count": unpriced}
        emit_notification(
            space, level="warning", event="events.venue_fee_stopped",
            title=gettext("%(count)s venue fees were not raised") % {"count": len(rows)},
            body=gettext("Their events are over, so the app no longer tries. Total: %(total)s. The newest are: "
                         "%(events)s. Find the others among the finished events in the Events list: each one's "
                         "ticketing page shows under Venue fee that it could not be charged. Charge now works "
                         "there unless the event is marked completed; then collect the amount yourself.") % {
                "total": total, "events": "; ".join(row.event.title for row in rows[:3])},
            url_path=local_link(space, "admin", "events"), readers=may_handle_all, family="events",
        )
