"""backend-B09-r2: a new staff route that returns money, personal details or a stored file takes a decision.

Static (`sensitive_route_walk`), no database.
"""
from tests.admin_api.sensitive_route_decisions import DECISIONS
from tests.admin_api.sensitive_route_walk import sensitive_handlers

# Routes this round closed: each must keep the named check.
FIXED = {
    "admin_api.views_lending_history.InventoryLendingHistoryView.get": ("unit", "window"),
    "operations.views_ledger.LedgerView.get": ("unit",),
    "operations.views_ledger.LedgerExportView.get": ("unit",),
    "operations.views_report_schedules.ReportScheduleRunNowView.post": ("unit",),
    "operations.views_report_export_jobs.ReportExportJobDownloadView.get": ("unit",),
    "payments.views_finance.FinanceSummaryView.get": ("unit",),
    "payments.views_finance.EventFinanceView.get": ("unit",),
    "payments.views_ledger.LedgerEntryListView.get": ("unit",),
    "payments.views_accounting_export.AccountingJournalExportView.get": ("unit",),
    "payments.event_payouts.views_finance.FinancePayoutListView.get": ("unit",),
    "payments.event_payouts.views_finance.DownloadExportView.get": ("unit",),
    "events.hackathons.views_review.ApplicationListView.get": ("unit",),
}


def _recorded():
    return {key: decision for decision, keys in DECISIONS.items() for key in keys}


def test_every_sensitive_staff_handler_has_the_recorded_decision():
    found, recorded = sensitive_handlers(), _recorded()
    new = sorted(f"{key}: {found[key]}" for key in found.keys() - recorded.keys())
    changed = sorted(f"{key}: was {recorded[key]}, now {found[key]}"
                     for key in found.keys() & recorded.keys() if found[key] != recorded[key])
    gone = sorted(recorded.keys() - found.keys())
    assert not (new or changed or gone), (
        "Decide these staff handlers (narrow to the reader's unit, require the personal-data window, or record "
        f"that the role permission is enough) in sensitive_route_decisions. New: {new}. Changed: {changed}. "
        f"No longer sensitive or renamed: {gone}.")


def test_the_routes_this_round_closed_keep_their_checks():
    found = sensitive_handlers()
    for key, checks in FIXED.items():
        assert key in found, key
        for check in checks:
            assert check in found[key].split(" | ")[1], (key, check, found[key])
