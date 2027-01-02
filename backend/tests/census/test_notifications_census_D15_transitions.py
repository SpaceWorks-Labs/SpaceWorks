"""Independent writer dispositions with explicit surfaces and behavioral oracles.

This reviewed slice is deliberately finite. The all-writer obligation stays pinned
until the remaining writers and dynamic audit outcomes have equally strong joins.
"""
import ast

import pytest
from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.census.test_notifications_census_D15_source import inventory, manifest, reachable, assert_exact, SINKS

pytestmark = pytest.mark.area_notifications
LOAN_PROOF = "tests/hardware_requests/test_issue_return_notification_surface_parity.py::test_issue_return_and_replay_have_one_confirmation_per_outcome"
KIOSK_PROOF = "tests/hardware_requests/test_issue_return_notification_surface_parity.py::test_reviewed_kiosk_replay_uses_real_notifiers_once"
TRANSITIONS = {
    "apps/hardware_requests/direct_loan_workflow.py::issue_direct_loan":
        ("notify", 602, ("web", "native"), LOAN_PROOF,
         ('"direct", "public"', '"web", "native"', 'intents.count() == before', '"invalid_transition"')),
    "apps/hardware_requests/direct_loan_returns.py::return_direct_loan":
        ("notify", 602, ("web", "native"), LOAN_PROOF,
         ('"direct", "public"', '"web", "native"', 'intents.count() == before', '"invalid_transition"')),
    "apps/hardware_requests/self_checkout_issue.py::checkout_tool":
        ("notify", 602, ("web", "native"), LOAN_PROOF,
         ('"direct", "public"', '"web", "native"', 'intents.count() == before', '"invalid_transition"')),
    "apps/hardware_requests/self_checkout_returns.py::return_tool":
        ("notify", 602, ("web", "native"), LOAN_PROOF,
         ('"direct", "public"', '"web", "native"', 'intents.count() == before', '"invalid_transition"')),
    "apps/hardware_requests/handover_workflow.py::issue_request":
        ("notify", 602, ("kiosk", "device"), KIOSK_PROOF,
         ('real_issued', 'real_returned', 'first.data == replay.data', '"issued"', '"returned"')),
    "apps/hardware_requests/notification_loan_lifecycle.py::notify":
        ("notify", 602, ("web", "native"), LOAN_PROOF,
         ('"loan.lifecycle_confirmed"', 'intents.count() == before', 'source_eligible(row)')),
}
# Dynamic audit parameters are independent of the current notification registry.
# The helper itself records item receipts; its owning commands own notification.
FINITE_AUDITS = {
    "apps/hardware_requests/direct_loan_audit.py::record_item_logs":
        ("action", {"admin_direct.checked_out", "admin_direct.returned"}),
}


def validate_dispositions(actual, reviewed):
    stale = set(reviewed) - set(actual)
    assert not stale, {"stale_dispositions": sorted(stale)}
    for identity, (disposition, decision, surfaces, citation, oracles) in reviewed.items():
        assert disposition in {"notify", "audit_only", "private_staged", "historical_import"}, identity
        assert decision in {602, 605, 606, 608, 612}, identity
        assert surfaces and len(surfaces) == len(set(surfaces)), identity
        assert_cited(citation, *oracles)


def test_reviewed_writer_dispositions_keep_their_behavioral_joins():
    data = inventory()
    validate_dispositions(data["writers"], TRANSITIONS)
    by_identity = {entry[0]: name for name, entry in data["functions"].items()}
    for identity, row in TRANSITIONS.items():
        assert data["writers"][identity] == manifest("writers")[identity]
        if row[0] == "notify":
            assert reachable(data, by_identity[identity], SINKS), identity


def test_finite_dynamic_item_audits_match_every_real_caller():
    data = inventory()
    by_identity = {entry[0]: name for name, entry in data["functions"].items()}
    for identity, (parameter, expected) in FINITE_AUDITS.items():
        helper = by_identity[identity]
        callers = {caller for caller, callee in data["edges"] if callee == helper}
        assert callers == {"apps.hardware_requests.direct_loan_workflow.issue_direct_loan",
                           "apps.hardware_requests.direct_loan_returns.return_direct_loan"}
        from tests.notifications.test_fix4_reviewed_writers import function_source
        found = set()
        for caller in callers:
            tree = ast.parse(function_source(data["functions"][caller][0]))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "record_item_logs":
                    assert isinstance(node.args[1], ast.Constant)
                    found.add(node.args[1].value)
        assert found == expected
        helper_tree = ast.parse(function_source(identity))
        actions = [node.args[1] for node in ast.walk(helper_tree) if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute) and node.func.attr == "record"]
        assert len(actions) == 2 and all(isinstance(node, ast.Name) and node.id == parameter for node in actions)


def test_disposition_guard_refuses_stale_identity_and_lost_behavioral_oracle():
    sample = next(iter(TRANSITIONS))
    with pytest.raises(AssertionError, match="stale_dispositions"):
        validate_dispositions({}, {sample: TRANSITIONS[sample]})
    row = TRANSITIONS[sample]
    with pytest.raises(AssertionError, match="no longer asserts"):
        validate_dispositions({sample: "digest"}, {sample: (*row[:-1], ("missing-behavioral-oracle-D15",))})
