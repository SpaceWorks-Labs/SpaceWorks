"""Audit entries of workflows whose money one session may read and another may not (decisions 2471, 2472, 2474).

The entry itself is always there and always counted: that something happened is no secret to an audit reader. Who did it,
what it was about and its details open only in the session the workflow's own screen asks for, because a winner submits
payee details and a claimant a claim, so the actor alone already names the person the money goes to. No filter by person
or by target matches a hidden entry: a hit would tell what the row does not.
"""
from django.db.models import Q
from django.utils.translation import gettext

#: Entries read in a full browser session only, by the beginning of their action.
BROWSER_ACTIONS = ("event.prize.", "finance.event_payout.", "finance.attachment.")
#: Entries that staff also read on their own phone, never through an access token or a connected app.
OWN_DEVICE_ACTIONS = ("event.reimbursement.",)
#: Entries that carry the `source_kind` of a finance-ledger entry; `payments.ledger_sources` says who may see it.
LEDGER_ACTIONS = ("ledger.entry_created", "ledger.entry_voided", "ledger.expense_recorded")
TARGET_FILTERS = ("actor", "target_id", "member", "person")


class EntrySession:
    """What one request may read. Without a request it is the narrowest session, so a forgotten one hides too much."""

    def __init__(self, request=None):
        from apps.payments.ledger_sources import OPEN_SOURCES, LedgerSession
        from apps.payments.payout_session import full_session, own_payout_session
        self.full = request is not None and full_session(request)
        hidden = () if self.full else BROWSER_ACTIONS
        self.hidden_actions = hidden if request is not None and own_payout_session(request) else (
            *BROWSER_ACTIONS, *OWN_DEVICE_ACTIONS)
        self.sources = LedgerSession(request).sources if request is not None else OPEN_SOURCES

    @classmethod
    def browser(cls):
        """For a file that only a full browser session could ask for, written later without its request."""
        session = cls()
        session.full, session.hidden_actions, session.sources = True, (), None
        return session

    def hides(self, row):
        if row.action.startswith(self.hidden_actions):
            return True
        return (self.sources is not None and row.action in LEDGER_ACTIONS
                and (row.meta or {}).get("source_kind") not in self.sources)

    def readable(self, queryset):
        """Only the entries whose content this session reads: the SQL twin of ``hides``."""
        for prefix in self.hidden_actions:
            queryset = queryset.exclude(action__startswith=prefix)
        if self.sources is None:
            return queryset
        return queryset.filter(~Q(action__in=LEDGER_ACTIONS) | Q(meta__source_kind__in=sorted(self.sources)))

    def searchable(self, queryset, filters):
        """The entries a filter may look through: one by person or target leaves the hidden ones out."""
        return self.readable(queryset) if any(filters.get(name) not in (None, "") for name in TARGET_FILTERS) else queryset


def hidden_actor():
    """In the place of the name, so an entry without one is not taken for the system's own."""
    return gettext("Shown in the browser only")
