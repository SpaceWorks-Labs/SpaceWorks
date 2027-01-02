"""Tie lending's live routes/capabilities to CX11b's executable switch matrices.

This supplements their behavior assertions with area-specific drift detection;
it does not treat a source citation as a successful execution.
"""
import ast
from pathlib import Path

import pytest
from django.urls import get_resolver

from apps.makerspaces.capability_definitions import FEATURES
from apps.makerspaces.module_registry import core_module_keys
from tests.modules.switch_matrix_helpers import _walk, _methods, route_map, variant_cases

pytestmark = [pytest.mark.area_request_workflow, pytest.mark.area_lending,
              pytest.mark.area_guest_handover, pytest.mark.area_evidence_uploads]
TESTS = Path(__file__).resolve().parents[1]
PROOFS = {
    "loans.renewals": ("test_loan_switches_cx11b_p1.py", "test_renewal_switch_keeps_issued_loan_and_restores_due_extension"),
    "loans.waitlist": ("test_loan_switches_cx11b_p1.py", "test_waitlist_switch_keeps_the_same_owner_entry"),
    "loans.withdrawals": ("test_loan_switches_cx11b_p1.py", "test_withdraw_switch_preserves_pending_request_then_restores_owner_command"),
    "loans.limits": ("test_loan_policy_switches_cx11b_p1.py", "test_limits_policy_off_allows_admission_on_restores_the_saved_cap_without_writes"),
    "loans.reservations": ("test_loan_policy_switches_cx11b_p1.py", "test_reservation_policy_retains_window_and_refuses_selection_while_off"),
    "loans.pickup_windows": ("test_loan_expiry_switch_cx11b_p1.py", "test_expiry_worker_off_keeps_reservation_and_restore_releases_once"),
    "loans.kit_checklist": ("test_loan_policy_switches_cx11b_p1.py", "test_kit_checklist_policy_hides_and_restores_the_same_required_components"),
    "loans.fee_waivers": ("test_fee_waiver_switch_cx11b_p1.py", "test_fee_waiver_tools_restore_existing_entitlement_with_optional_rail"),
    "loans.enabled": ("test_workflow_routes_cx11b_g4.py", "test_request_command_changes_exact_domain_rows_and_restores"),
    "charges.loans": ("test_mod1b_loan_money_rail.py", "test_charges_off_records_no_loan_money_and_never_blocks_the_handover"),
    "inventory.self_checkout": ("test_checkout_switches_cx11b_p1.py", "test_self_checkout_switch_keeps_existing_direct_handout"),
    "inventory.contact_self_checkout": ("test_checkout_switches_cx11b_p1.py", "test_contact_checkout_policy_off_refuses_taking_but_preserves_returns_and_restores"),
    "inventory.kiosk": ("test_checkout_switches_cx11b_p1.py", "test_kiosk_switch_restores_the_same_station"),
}


def owned_operations():
    found = set()
    for template, entry in _walk(get_resolver().url_patterns):
        module = getattr(getattr(entry.callback, "cls", None), "__module__", "")
        if not module.startswith(("apps.hardware_requests.", "apps.evidence.",
                                  "apps.makerspaces.kiosk_", "apps.makerspaces.station_operator")):
            continue
        path = "/" + template.lstrip("^")
        if path.startswith("/api") and "(?" not in path and "$" not in path:
            found.update((method, path) for method in _methods(entry.callback))
    return found


def test_all_owning_area_http_methods_are_in_the_shared_switch_census():
    operations = owned_operations()
    assert operations
    state = route_map()
    variants = {case[2] for case in variant_cases()}
    # The core retention PATCH has no switch to inherit. Its real method/role
    # matrix is test_route_authority_cx9_wp1r3b, enumerated from evidence.urls.
    core_methods = {("PATCH", "/api/v1/admin/makerspaces/<int:makerspace_id>/evidence-retention"),
                    # Its GET is not a gated surface in the snapshot, so the PUT has nothing to inherit; its
                    # request_workflow + loans.enabled switch is proved by test_depth_routes_cx11b_g4 (PUT case).
                    ("PUT", "/api/v1/admin/makerspace/<int:makerspace_id>/loan-reservation-policy")}
    assert operations - set(state["base"]) - variants - core_methods == set()


def test_every_registered_loan_policy_has_an_existing_asserting_switch_proof():
    keys = {key for key, definition in FEATURES.items()
            if key.startswith("loans.") or definition.parent_module in {"request_workflow", "guest_handover", "evidence_uploads"}
            or key in {"inventory.self_checkout", "inventory.contact_self_checkout", "inventory.kiosk"}}
    assert keys == set(PROOFS)
    for key in sorted(keys):
        filename, name = PROOFS[key]
        tree = ast.parse((TESTS / "hardware_requests" / filename).read_text(encoding="utf-8-sig"))
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
        direct = any(isinstance(node, ast.Assert) for node in ast.walk(function))
        delegated = any(isinstance(node, ast.Call) and ast.unparse(node.func) == "prove_route"
                        for node in ast.walk(function))
        assert direct or delegated, (key, filename, name)
        if delegated:
            helper = ast.parse((TESTS / "inventory/switch_support_cx11b_p1.py").read_text(encoding="utf-8-sig"))
            runner = next(node for node in helper.body if isinstance(node, ast.FunctionDef) and node.name == "prove_route")
            assert any(isinstance(node, ast.Assert) and "response_pair" in ast.unparse(node.test)
                       for node in ast.walk(runner))


def test_evidence_has_no_optional_module_or_child_capability_switch():
    assert "evidence_uploads" in core_module_keys()
    assert {key for key, definition in FEATURES.items() if definition.parent_module == "evidence_uploads"} == set()
