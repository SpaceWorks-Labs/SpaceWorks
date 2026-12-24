"""Archived rows that must not come back as they were, because a record that stays says more.

Orders, refunds and sent messages cannot be rolled back. A row that does roll back would
contradict them: a refunded ticket would be valid again, a spent promo code would give its
discount twice, and a message would go to everybody a second time. ``stale_rows`` finds
those rows while the live ones still exist and says which fields differ when they return;
``ArchiveSkips`` applies the changes to the preview's walk and to the insert alike. The
lists name each row, so that staff can decide what is left to do. They are kept with the
restore in plain text, so they never hold a value the space stores sealed (a guest's name, a
message's subject).
"""

from collections import defaultdict
from dataclasses import dataclass, field

from django.apps import apps
from django.utils import timezone

LIVE_REGISTRATION = ("pending_approval", "registered", "waitlisted")


@dataclass
class StaleRows:
    changes: dict = field(default_factory=lambda: defaultdict(dict))  # label -> pk -> fields
    tickets_cancelled: list = field(default_factory=list)
    promo_uses_kept: list = field(default_factory=list)

    def report(self):
        return {"tickets_cancelled": self.tickets_cancelled, "promo_uses_kept": self.promo_uses_kept}


def stale_rows(makerspace, archive):
    found = StaleRows()
    _refunded_tickets(makerspace, archive, found)
    _spent_codes(makerspace, archive, found)
    return found


def _fields(archive, label):
    return {int(row["pk"]): row["fields"] for row in archive.rows(label)}


def _refunded_tickets(makerspace, archive, found):
    """A void seat of an order that stays means its place was given up; the ticket stays cancelled."""
    label = "events.EventRegistration"
    archived = {pk: row for pk, row in _fields(archive, label).items() if row["status"] in LIVE_REGISTRATION}
    if not archived:
        return
    links = {pk: row.get("registration") for pk, row in _fields(archive, "events.EventOrderSeat").items()}
    seats = apps.get_model("events.EventOrderSeat")._base_manager.filter(makerspace_id=makerspace.pk, status="void")
    for seat in seats.select_related("registration__member", "event").order_by("pk"):
        live = seat.registration
        pk = int(live.pk if live else links.get(seat.pk) or 0)
        if pk not in archived or (live and live.status != "cancelled"):
            continue
        row = archived[pk]
        # When it was cancelled stays true as well, so that no new time to undo it begins.
        found.changes[label][pk] = {
            "status": "cancelled", "status_before_cancel": live.status_before_cancel if live else row["status"],
            "version": live.version if live else int(row.get("version") or 1) + 1,
            "cancelled_at": ((live and live.cancelled_at) or seat.voided_at or timezone.now()).isoformat()}
        member = live.member if live else None
        found.tickets_cancelled.append({
            "pk": pk, "name": seat.event.title,
            "person": (member.display_name or member.username) if member else ""})


def _spent_codes(makerspace, archive, found):
    label = "events.EventPromoCode"
    archived = _fields(archive, label)
    if not archived:
        return
    codes = apps.get_model(label)._base_manager.filter(makerspace_id=makerspace.pk, pk__in=list(archived))
    for code in codes.select_related("event").order_by("pk"):
        backup, limit = int(archived[code.pk]["uses"]), int(archived[code.pk]["max_uses"])
        if code.uses == backup:
            continue
        # The limit may have been raised since; it can never be below the uses.
        limit = max(limit, code.uses)
        found.changes[label][code.pk] = {"uses": code.uses, "max_uses": limit}
        found.promo_uses_kept.append({"pk": code.pk, "name": code.event.title, "backup": backup,
                                      "uses": code.uses, "limit": limit})


__all__ = ("StaleRows", "stale_rows")
