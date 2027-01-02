"""What recorded a finance-ledger entry decides which session sees it and how it is voided (224c, 2471, 2472).

Every entry names its source (`source_kind`, see `ledger_api`), and `SOURCES` lists every one. An entry shows in the
session that the source's own screen asks for; a source that is not listed is shown in a full browser session only.
Many sources keep a state of their own (a prize is paid, a trip is booked), and a void must never leave that state
standing without its money, so each source says what a void of its entry does at the other end.
`tests/payments/test_ledger_source_voids.py` turns red for a new source without a row here.
"""
from typing import NamedTuple

from django.apps import apps as django_apps
from django.utils.module_loading import import_string
from django.utils.translation import gettext, gettext_noop

from apps.payments import ledger_api, payout_session
from apps.payments.exceptions_ledger import LedgerConflict

ANYONE, OWN_DEVICE, BROWSER = "anyone", "own_device", "browser"
#: What voiding the entry does at the other end.
NO_STATE = "no state there"  # nothing else claims that the money moved
FOLLOWS = "follows the entry"  # the other end reads the live entry, so a void opens it again
REFUSED = "refused"  # undone where it was recorded, which voids the entry too
BOTH = "both sides"  # `void` names the function that voids the entry and puts the other end right in one transaction


class Source(NamedTuple):
    shown_to: str
    on_void: str
    row: tuple = ()  # (model, its field, the entry's field): the other end, when that is a row which may be gone
    tab: str = ""  # the event tab with the undo
    sentence: str = ""
    void: str = ""


SOURCES = {
    "manual": Source(ANYONE, NO_STATE),
    "cash_handover": Source(ANYONE, FOLLOWS),  # the cash-in-hand report
    "procurement.to_buy": Source(ANYONE, FOLLOWS),  # `services_bought.purchase_recorded`
    "repairs.payout": Source(ANYONE, FOLLOWS),  # `Issue.live_payout_id`
    "maintenance.log": Source(ANYONE, NO_STATE),  # the log says what the work cost, not that it was paid
    "maintenance.subject_log": Source(ANYONE, NO_STATE),
    "events.prize_payout": Source(
        BROWSER, REFUSED, ("events.HackathonPrizePayout", "ledger_entry_id", "pk"), "judging",
        gettext_noop("This entry belongs to a prize payout. Reverse the payout in the event's Judging tab instead.")),
    "events.prize_recovery": Source(
        BROWSER, BOTH, ("events.HackathonPrizeOutcome", "ledger_entry_id", "pk"),
        void="apps.events.judging.prize_repayment_void.void_repayment"),
    # Decision 2472: staff may handle reimbursements on their own phone, never with an access token or a connected app.
    "events.reimbursement_direct_booking": Source(
        OWN_DEVICE, REFUSED, ("event_reimbursements.GrantAward", "uuid", "source_id"), "reimbursements",
        gettext_noop("This entry belongs to a booked trip. Cancel the booking in the event's Travel support tab instead.")),
}
OPEN_SOURCES = frozenset(kind for kind, source in SOURCES.items() if source.shown_to == ANYONE)
OWN_DEVICE_SOURCES = frozenset(kind for kind, source in SOURCES.items() if source.shown_to == OWN_DEVICE)


class LedgerSession:
    """The sources one request may see. ``browser_only`` counts the movements left out of its totals."""

    def __init__(self, request):
        self.sources = (None if payout_session.full_session(request) else
                        OPEN_SOURCES | OWN_DEVICE_SOURCES if payout_session.own_payout_session(request) else OPEN_SOURCES)
        self.browser_only = 0

    def shows(self, source_kind):
        if self.sources is None or source_kind in self.sources:
            return True
        self.browser_only += 1
        return False

    def split(self, entries):
        """(entries this session sees, the ones it does not)"""
        if self.sources is None:
            return entries, entries.none()
        return entries.filter(source_kind__in=self.sources), entries.exclude(source_kind__in=self.sources)


def require_source_session(request, entry):
    """The same refusal as the screen of the workflow that recorded the entry."""
    if not LedgerSession(request).shows(entry.source_kind):
        payout_session.require_full_session(request)


def with_other_end(entries):
    """The pks of these entries whose workflow still has its row; a purged module or a deleted event has none."""
    wanted, found = {}, set()
    for entry in entries:
        source = SOURCES.get(entry.source_kind)
        if source and source.row:
            wanted.setdefault(source.row, {})[str(getattr(entry, source.row[2]))] = entry.pk
    for (label, field, _entry_field), keys in wanted.items():
        try:
            rows = django_apps.get_model(label)._base_manager.filter(**{f"{field}__in": list(keys)})
        except LookupError:  # the module is not installed here
            continue
        found |= {keys[str(value)] for value in rows.values_list(field, flat=True) if str(value) in keys}
    return found


def undo_paths(entries):
    """{entry pk: where its workflow undoes it}, only for live entries that cannot be voided on their own."""
    refused = [entry for entry in entries if entry.voided_at is None
               and entry.source_kind in SOURCES and SOURCES[entry.source_kind].on_void == REFUSED]
    there, paths = with_other_end(refused), {}
    for entry in refused:
        if entry.pk in there:
            event_id = entry.event_id or entry.event_id_snapshot
            tab = SOURCES[entry.source_kind].tab
            paths[entry.pk] = f"/admin/events?event={event_id}&eventTab={tab}" if event_id else "/admin/events"
    return paths


def void_entry(request, entry, reason):
    """Void one entry from the ledger screen, with what its source asks for."""
    source = SOURCES.get(entry.source_kind)
    if source is None or entry.voided_at is not None or not source.row:
        return ledger_api.void(entry, request.user, reason)
    path = undo_paths([entry]).get(entry.pk)
    if path:
        raise LedgerConflict(gettext(source.sentence), "ledger_entry_undone_elsewhere", undo_path=path)
    if source.on_void == BOTH and with_other_end([entry]):
        return import_string(source.void)(entry, request.user, reason)
    payout_session.require_full_session(request)  # its workflow is gone, so this is the only place left
    return ledger_api.void(entry, request.user, reason)
