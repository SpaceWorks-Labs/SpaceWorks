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

from .space_restore_answers import keep_answers
from .space_restore_departures import keep_departures
from .space_restore_managers import nobody_manages
from .space_restore_refunds import ended_since
from .space_restore_withdrawals import keep_withdrawals, report as withdrawals_report

LIVE_REGISTRATION = ("pending_approval", "registered", "waitlisted")
UNSENT = ("scheduled", "queued", "sending")
CAMPAIGNS = {"events.EventBroadcast": ("event", "title"), "bookings.BookingBroadcast": ("space", "name")}


@dataclass
class StaleRows:
    changes: dict = field(default_factory=lambda: defaultdict(dict))  # label -> pk -> fields
    tickets_cancelled: list = field(default_factory=list)
    promo_uses_kept: list = field(default_factory=list)
    broadcasts_cancelled: list = field(default_factory=list)
    left_out: dict = field(default_factory=dict)  # label -> pks that do not come back at all
    explained: set = field(default_factory=set)  # payments whose record comes back ended, and is listed or counted
    withdrawals: dict = field(default_factory=dict)  # label -> pks of what somebody withdrew since, and that stays so
    released: dict = field(default_factory=dict)  # label -> how many archived rows somebody gave up since
    erased_memberships: set = field(default_factory=set)  # memberships this space erased since
    erased_guests: set = field(default_factory=set)  # accounts of guest-pass holders this space erased since
    no_manager_left: bool = False  # nobody could change the settings of the whole space after the restore

    def report(self):
        return {"tickets_cancelled": self.tickets_cancelled, "promo_uses_kept": self.promo_uses_kept,
                "broadcasts_cancelled": self.broadcasts_cancelled,
                "withdrawals_kept": withdrawals_report(self.withdrawals, self.released),
                "no_manager_left": self.no_manager_left}


def stale_rows(makerspace, archive):
    found = StaleRows()
    _refunded_tickets(makerspace, archive, found)
    ended_since(makerspace, archive, found)
    _spent_codes(makerspace, archive, found)
    _sent_broadcasts(makerspace, archive, found)
    keep_withdrawals(makerspace, archive, found)  # last: it adds to the changes above
    keep_answers(makerspace, archive, found)
    keep_departures(makerspace, archive, found)
    found.no_manager_left = nobody_manages(archive, found.changes)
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
            "pk": pk, "kind": str(apps.get_model(label)._meta.verbose_name),
            "name": seat.event.title,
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


def _sent_broadcasts(makerspace, archive, found):
    """The deliveries made since go with the live row, so nothing else would stop a second send."""
    for label, (place, name) in CAMPAIGNS.items():
        model = apps.get_model(label)
        archived = {pk: row for pk, row in _fields(archive, label).items() if row["status"] in UNSENT}
        if not archived:
            continue
        live = {row.pk: row for row in model._base_manager.filter(
            makerspace_id=makerspace.pk, pk__in=list(archived)).select_related(place)}
        for pk, row in sorted(archived.items()):
            now = live.get(pk)
            if row["status"] == "scheduled" and now and now.status == "scheduled" and now.version == int(row["version"]):
                continue  # still waiting for its time, unchanged: nothing was sent
            change = {"status": "cancelled", "completed_at": timezone.now().isoformat()}
            if "available_at" in row:
                change["available_at"] = None
            found.changes[label][pk] = change
            found.broadcasts_cancelled.append({
                "pk": pk, "name": getattr(getattr(now, place), name) if now else "",
                "written_at": row.get("created_at") or "", "backup": row["status"], "now": now.status if now else ""})


__all__ = ("CAMPAIGNS", "StaleRows", "stale_rows")
