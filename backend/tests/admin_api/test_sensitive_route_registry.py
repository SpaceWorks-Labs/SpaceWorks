"""backend-B09-r2: a new staff route that returns money, personal details or a stored file takes a decision.

Static (`sensitive_route_walk`), no database.
"""
import hashlib
from importlib import import_module

from tests.admin_api.sensitive_route_walk import CHECKS, decision_of, sensitive_handlers
from tests.admin_api.sensitive_routes import rows
from tests.admin_api.sensitive_routes._baseline import BASELINE

# Only ever lower this: it is the number of rows still standing without a written reason.
CEILING = 1006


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


def problems(found, recorded, baseline, ceiling):
    """Everything wrong with the recorded rows; empty when each route has a current, explained decision."""
    out = [f"new route, record it with a reason: {key}: {found[key]}" for key in sorted(found.keys() - recorded.keys())]
    out += [f"changed: {key}: was {recorded[key][0]}, now {found[key]}"
            for key in sorted(found.keys() & recorded.keys()) if found[key] != recorded[key][0]]
    out += [f"no longer sensitive or renamed: {key}" for key in sorted(recorded.keys() - found.keys())]
    used = set()
    for key, (decision, reason) in sorted(recorded.items()):
        line = hashlib.sha256(f"{key} {decision}".encode()).hexdigest()[:12]
        if reason:
            if len(reason.strip()) < 20:
                out.append(f"reason too short to say anything: {key}")
        elif line in baseline:
            used.add(line)
        else:
            out.append(f"no written reason: {key}: {decision}")
    out += [f"remove from the baseline: {line}" for line in sorted(baseline - used)]
    if len(baseline) != ceiling:
        out.append(f"the baseline holds {len(baseline)} rows and CEILING says {ceiling}; it may only shrink")
    return out


def test_every_sensitive_staff_route_has_a_current_explained_row():
    wrong = problems(sensitive_handlers(), rows(), BASELINE, CEILING)
    assert not wrong, "Fix tests/admin_api/sensitive_routes/: " + "; ".join(wrong)


def test_a_new_route_cannot_be_pasted_in_without_a_reason():
    found = {"app.views.NewView.get": "person | permission"}
    pasted = {"app.views.NewView.get": ("person | permission", "")}
    assert problems(found, pasted, frozenset(), 0) == ["no written reason: app.views.NewView.get: person | permission"]
    line = hashlib.sha256(b"app.views.NewView.get person | permission").hexdigest()[:12]
    assert problems(found, pasted, frozenset({line}), 0), "adding to the baseline must fail"


def test_a_lost_check_leaves_the_baseline_and_needs_a_reason():
    line = hashlib.sha256(b"a.V.get money | unit").hexdigest()[:12]
    wrong = problems({"a.V.get": "money | permission"}, {"a.V.get": ("money | permission", "")}, frozenset({line}), 1)
    assert "no written reason: a.V.get: money | permission" in wrong


def test_every_named_check_function_exists():
    for dotted in sorted(CHECKS["unit"] | CHECKS["window"]):
        module, name = dotted.rsplit(".", 1)
        assert hasattr(import_module(module), name), dotted


def test_a_plain_name_of_a_person_counts_as_a_personal_detail():
    import ast

    from tests.admin_api import member_scope_walk
    handler = ast.parse("def get(self, request):\n    return {'name': registration.name}").body[0]
    assert decision_of([(member_scope_walk.__name__, handler)]).startswith("person")


def test_the_routes_this_round_closed_keep_their_checks():
    found = sensitive_handlers()
    for key, checks in FIXED.items():
        assert key in found, key
        for check in checks:
            assert check in found[key].split(" | ")[1], (key, check, found[key])
