"""What recorded a finance-ledger entry decides which session sees it and where it is undone (224c, 2471, 2472).

Every entry names its source (`source_kind`, see `ledger_api`). An entry shows in the session that the source's own
screen asks for. A source that is not listed here is shown in a full browser session only, so a new workflow is covered
before anybody thinks of it; `tests/payments/test_ledger_source_sessions.py` compares the lists with those screens.
"""
from django.utils.translation import gettext, gettext_noop

from apps.payments import payout_session
from apps.payments.exceptions_ledger import LedgerConflict

#: Money typed in by hand and spending whose own screen every staff session may read.
OPEN_SOURCES = frozenset({"manual", "cash_handover", "procurement.to_buy", "repairs.payout", "maintenance.log",
                          "maintenance.subject_log"})
#: Shown on the staff member's own phone too (decision 2472), never to an access token or a connected app.
OWN_DEVICE_SOURCES = frozenset({"events.reimbursement_direct_booking"})
#: Sources with an undo of their own, and the event tab it is on. Voiding only the entry would leave the payout or the
#: booking standing without its money.
UNDO = {
    "events.prize_payout": ("judging", gettext_noop(
        "This entry belongs to a prize payout. Reverse the payout in the event's Judging tab instead.")),
    "events.reimbursement_direct_booking": ("reimbursements", gettext_noop(
        "This entry belongs to a booked trip. Cancel the booking in the event's Travel support tab instead.")),
}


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


def undo_path(entry):
    """Where the workflow that recorded a live entry undoes it; empty when voiding the entry is the way."""
    if entry.voided_at is not None or entry.source_kind not in UNDO:
        return ""
    event_id = entry.event_id or entry.event_id_snapshot
    return f"/admin/events?event={event_id}&eventTab={UNDO[entry.source_kind][0]}" if event_id else "/admin/events"


def refuse_if_undone_elsewhere(entry):
    if undo_path(entry):
        raise LedgerConflict(gettext(UNDO[entry.source_kind][1]), "ledger_entry_undone_elsewhere",
                             undo_path=undo_path(entry))
