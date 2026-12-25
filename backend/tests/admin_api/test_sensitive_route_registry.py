"""backend-B09-r2: a new staff route that returns money, personal details or a stored file takes a decision.

Static (`sensitive_route_walk`), no database.
"""
import hashlib
from importlib import import_module

from tests.admin_api.sensitive_route_walk import CHECKS, decision_of, reached_by, sensitive_handlers
from tests.admin_api.sensitive_routes import rows
from tests.admin_api.sensitive_routes._baseline import BASELINE

# The frozen baseline, as one digest: swapping, adding or removing a line changes it.
BASELINE_DIGEST = "d37dfc88ae9d2683c731a9fb261db2a87472ae8f964d89dd6e2c0fb456f3172d"


def digest(baseline):
    return hashlib.sha256("\n".join(sorted(baseline)).encode()).hexdigest()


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


def problems(found, recorded, baseline):
    """Everything wrong with the recorded rows; empty when each route has a current, explained decision."""
    out = [f"new route, record it with a reason: {key}: {found[key]}" for key in sorted(found.keys() - recorded.keys())]
    out += [f"changed: {key}: was {recorded[key][0]}, now {found[key]}"
            for key in sorted(found.keys() & recorded.keys()) if found[key] != recorded[key][0]]
    out += [f"no longer sensitive or renamed: {key}" for key in sorted(recorded.keys() - found.keys())]
    for key, (decision, reason) in sorted(recorded.items()):
        if reason:
            if len(reason.strip()) < 20:
                out.append(f"reason too short to say anything: {key}")
        elif f"{key} {decision}" not in baseline:
            out.append(f"no written reason: {key}: {decision}")
    return out


def test_every_sensitive_staff_route_has_a_current_explained_row():
    wrong = problems(sensitive_handlers(), rows(), BASELINE)
    assert not wrong, "Fix tests/admin_api/sensitive_routes/: " + "; ".join(wrong)


def test_the_baseline_is_frozen():
    assert digest(BASELINE) == BASELINE_DIGEST, "Never edit _baseline.py: write the reason in the route's own row."
    line = sorted(BASELINE)[0]
    swapped = BASELINE - {line} | {line.split(" ")[0] + " money | permission"}
    assert digest(swapped) != BASELINE_DIGEST
    assert digest(BASELINE | {"app.views.NewView.get person | permission"}) != BASELINE_DIGEST


def test_a_new_route_cannot_be_pasted_in_without_a_reason():
    found = {"app.views.NewView.get": "person | permission"}
    pasted = {"app.views.NewView.get": ("person | permission", "")}
    assert problems(found, pasted, BASELINE) == ["no written reason: app.views.NewView.get: person | permission"]


def test_a_lost_check_needs_a_reason():
    wrong = problems({"a.V.get": "money | permission"}, {"a.V.get": ("money | permission", "")},
                     frozenset({"a.V.get money | unit"}))
    assert wrong == ["no written reason: a.V.get: money | permission"]


def test_every_named_check_function_exists():
    for dotted in sorted(CHECKS["unit"] | CHECKS["window"]):
        module, name = dotted.rsplit(".", 1)
        assert hasattr(import_module(module), name), dotted


def test_a_plain_name_of_a_person_counts_as_a_personal_detail():
    import ast

    from tests.admin_api import member_scope_walk
    handler = ast.parse("def get(self, request):\n    return {'name': registration.name}").body[0]
    assert decision_of([(member_scope_walk.__name__, handler)]).startswith("person")


def test_a_helper_that_only_shows_what_is_closed_is_no_unit_check():
    import ast

    def reached(name):
        handler = ast.parse(f"def get(self, request):\n    return {name}(request.user, 1)").body[0]
        return reached_by([("apps.machines.unit_access", handler)]) & CHECKS["unit"]
    assert reached("unit_people")
    assert not reached("people_to_show")


def test_the_routes_this_round_closed_keep_their_checks():
    found = sensitive_handlers()
    for key, checks in FIXED.items():
        assert key in found, key
        for check in checks:
            assert check in found[key].split(" | ")[1], (key, check, found[key])
