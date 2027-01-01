"""Decision 2471, the other half: not only a write beside a guarded read, but every read that arrives at the money itself.

`test_writes_ask_like_reads.py` starts from the reads that ask for a session, so a read that forgot to ask hides itself
and everything beside it. This starts from the tables: the finance ledger, every table that points at an entry of it, and
the event payouts. A GET, or a report, that arrives there asks for the session, leaves the entries out (`LedgerSession`),
or is listed below with the reason.
"""
from importlib import import_module

from django.apps import apps
from django.urls import get_resolver

from apps.operations.report_registry import REPORT_REGISTRY
from apps.payments.models_ledger_entries import LedgerEntry
from apps.payments.payout_session import is_payout_report
from tests.admin_api import member_scope_walk as walk
from tests.admin_api import sensitive_route_walk as sensitive

SESSION = ("apps.payments.payout_session.", "apps.payments.event_payouts.authority.require_payout_session",
           "apps.payments.ledger_sources.LedgerSession", "apps.payments.ledger_sources.require_source_session")
#: Its entries come from an open source (`ledger_sources.OPEN_SOURCES`): what a repair cost shows on the repair itself.
OPEN_TABLES = {"maintenance.IssueReport"}
ANNOUNCED = "The announced result; the payout tables only answer whether a prize is settled."
COUNTS = "Counts what is unpaid or would be deleted, no amount and no person."
BOUGHT = "Only whether the item's own purchase is in the ledger, an open source."
READS = {
    "events.judging.views_results.ResultsCorrect.get": ANNOUNCED,
    "events.judging.views_results.ResultsFinalize.get": ANNOUNCED,
    "events.judging.views_results.ResultsPublish.get": ANNOUNCED,
    "maintenance.repairs.views_loan_handoff.LoanRepairsView.get": "The repair's own payout and purchases, open sources.",
    "makerspaces.views_module_purge.ModulePurgeView.get": COUNTS,
    "procurement.views_counts.ToBuyCountsView.get": BOUGHT,
    "procurement.views_items.ToBuyDetailView.get": BOUGHT,
    "procurement.views_items.ToBuyListCreateView.get": BOUGHT,
    "space_controls.views_controls.SpaceHealthDetailView.get": COUNTS,
    "space_controls.views_controls.SpaceHealthListView.get": COUNTS,
}
REPORTS = {
    "cash-in-hand": "Reads the cash hand-overs only, an open source.",
    "fablab-health": "Reads the currency of a machine's own maintenance costs, an open source.",
    "maintenance-activity": "Reads the currency of a machine's own maintenance costs, an open source.",
    "procurement-performance": "Reads the To-Buy purchases only, an open source.",
}


def guarded_tables():
    links = {field.related_model for field in LedgerEntry._meta.get_fields(include_hidden=True)
             if field.auto_created and field.related_model}
    payouts = {model for model in apps.get_models() if model.__module__.startswith("apps.payments.event_payouts.")}
    tables = {model for model in links | payouts | {LedgerEntry} if model._meta.label not in OPEN_TABLES}
    assert {"HackathonPrizePayout", "HackathonPrizeOutcome", "EventPayoutEntry"} <= {model.__name__ for model in tables}
    return {f"{model.__module__}.{model.__name__}" for model in tables}


def asks(reached):
    return any(name.startswith(SESSION) for name in reached)


def test_a_read_that_arrives_at_guarded_money_asks_for_the_session():
    tables, guarded, open_reads = guarded_tables(), 0, set()
    for view in set(walk._views(get_resolver())):
        for key, parts, *hooks in walk._handlers(view):
            if not key.endswith(".get"):
                continue
            reached = sensitive.reached_by([*parts, *(part for group in hooks for part in group)])
            if reached & tables:
                guarded += asks(reached)
                if not asks(reached):
                    open_reads.add(key)
    assert guarded > 15
    assert open_reads == set(READS), "Ask for the session, or add the read with the reason why it may stay open."


def test_a_report_that_arrives_at_guarded_money_is_a_payout_report():
    tables, guarded, open_reports = guarded_tables(), 0, set()
    for key, definition in REPORT_REGISTRY.items():
        module, name = definition.builder_path.rsplit(".", 1)
        builder = getattr(import_module(module), name)
        node = sensitive._defs(builder.__module__).get(name) or sensitive._defs(module).get(name)
        parts = [(module, node)] if node is not None else [
            (module, each) for each in sensitive._defs(module).values()]  # made by a factory: its whole module counts
        if sensitive.reached_by(parts) & tables:
            guarded += is_payout_report(definition)
            if not is_payout_report(definition):
                open_reports.add(key)
    assert guarded > 8
    assert open_reports == set(REPORTS), "Name the report in PAYOUT_REPORT_KEYS, or add it with the reason."
