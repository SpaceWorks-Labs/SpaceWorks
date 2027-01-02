"""Pinned map for test_evidence_preconditions_cx9_recon (CX9 C6 cells 29 guest_handover, 43 lending).

``CONSUMERS``: every function under ``backend/apps`` that calls ``evidence.consumption.mark_consumed``
-> the Hard Rule cases that function owns -> proofs. A proof is a citation of an existing test
(``path::test``, checked to exist and to still assert its oracle strings) or ``"here::<test>"`` for a
test in test_evidence_preconditions_cx9_recon. ``ENTRYPOINTS``: every caller of a consumer (the
census call graph, through the workflow barrels) and how it reaches the consumer's rules.
"""
HERE = "tests/hardware_requests/test_evidence_preconditions_cx9_recon.py"
MOD1 = "tests/test_mod1_hard_rules_exact.py"
TRANSITIONS = "tests/hardware_requests/test_cross_audit_transitions_cx9_wp1.py"
KIOSK = "tests/parity_0120/adapter_api/test_kiosk_checkout.py"
SUCCESS_DESK = "tests/hardware_requests/test_workflow_routes_cx11b_g4.py::test_request_command_changes_exact_domain_rows_and_restores"
SUCCESS_DIRECT = "tests/hardware_requests/test_direct_routes_cx11b_g4.py::test_direct_handout_method_proves_the_borrower_stock_and_evidence"
SUCCESS_SELF = "tests/hardware_requests/test_self_checkout_routes_cx11b_g4.py::test_self_checkout_route_performs_the_physical_evidence_workflow"

# (citation, oracle strings the cited body must still contain)
CONSUMERS = {
    "hardware_requests.handover_workflow::issue_request": {
        "missing_photo": [(f"{MOD1}::test_issue_without_an_uploaded_photo_is_refused_409_and_nothing_moves",
                           ("evidence_not_uploaded", "_snapshot(request, product, evidence) == before")),
                          ("tests/evidence/test_missing_finalization_cx7_r2.py::test_missing_sidecar_never_substitutes_for_uploaded_evidence",
                           ("evidence_not_uploaded",))],
        "missing_box_scan": [(f"{MOD1}::test_issue_without_a_box_scan_is_refused_400_and_nothing_moves",
                              ("validation_error", "_snapshot(request, product, evidence) == before"))],
        "quantity_cap": [(f"{MOD1}::test_issued_quantity_equals_the_accepted_quantity_never_the_requested_one", ("accepted",))],
        "success_once": [(SUCCESS_DESK, ('consumption_state == "consumed"',))],
    },
    "hardware_requests.return_workflow::return_items": {
        "blank_remark": [(f"{TRANSITIONS}::test_return_serializer_refusal_is_exact_and_attempts_no_write",
                          ("snapshot() == before", "no_domain_writes"))],
        "missing_photo": [(f"{TRANSITIONS}::test_return_domain_refusal_rolls_back_every_row",
                           ("evidence_not_uploaded", "wrong_box", "snapshot() == before"))],
        "terminal_states": [(f"{TRANSITIONS}::test_forbidden_review_and_return_states_have_exact_conflict_and_no_effect",
                             ("invalid_transition", "snapshot() == before"))],
        "success_once": [(SUCCESS_DESK, ('consumption_state == "consumed"',))],
    },
    "hardware_requests.direct_loan_workflow::issue_direct_loan": {
        "missing_photo": [("here::test_direct_handout_without_an_uploaded_photo_moves_nothing", ())],
        "no_tool": [("here::test_direct_handout_without_a_selected_tool_moves_nothing", ())],
        "success_once": [(SUCCESS_DIRECT, ('consumption_state == "consumed"', '"admin_direct.checked_out"'))],
    },
    "hardware_requests.direct_loan_returns::return_direct_loan": {
        "blank_remark": [("here::test_direct_return_blank_notes_is_field_keyed_and_moves_nothing", ())],
        "missing_photo": [("here::test_direct_return_without_an_uploaded_photo_moves_nothing", ()),
                          ("tests/test_admin_direct_loans.py::test_direct_return_rejects_not_uploaded_evidence", ("evidence_not_uploaded",))],
        "success_once": [(SUCCESS_DIRECT, ('"admin_direct.returned"',))],
    },
    "hardware_requests.self_checkout_issue::checkout_tool": {
        "missing_photo": [("here::test_self_checkout_without_an_uploaded_photo_moves_nothing", ()),
                          (f"{KIOSK}::test_issue_without_evidence_is_refused_and_creates_no_loan", ("400",))],
        "ineligible_tool": [(f"{KIOSK}::test_an_ineligible_tool_cannot_be_issued_even_with_a_valid_session_and_photo", ())],
        "success_once": [(SUCCESS_SELF, ('"public_tool.checked_out"', 'consumption_state == "consumed"'))],
    },
    "hardware_requests.self_checkout_returns::return_tool": {
        "blank_remark": [("here::test_self_checkout_return_blank_remark_is_field_keyed_and_moves_nothing", ()),
                         (f"{KIOSK}::test_return_needs_a_remark_and_a_photo", ("400",))],
        "success_once": [(SUCCESS_SELF, ('"public_tool.returned"',))],
    },
    "hardware_requests.problem_report_workflow::triage_problem_report": {
        # Evidence is optional at triage; a SUPPLIED photo must be uploaded and is consumed once.
        "missing_photo": [("here::test_triage_with_a_photo_that_was_never_uploaded_moves_nothing", ())],
        "success_once": [("tests/test_problem_report_triage.py::test_problem_report_evidence_is_finalized_in_post_mode",
                          ("ConsumptionState.CONSUMED",))],
    },
}
# Consumers outside the handover areas, with the cell that owns them.
OTHER_CONSUMERS = {
    "payments.ledger_api::_attach_receipt": "Ledger receipt photo: payments_ledger C6 (cell 192), not a handover.",
}

# caller -> consumer it reaches (all consumer rules apply to it) and its transport.
ENTRYPOINTS = {
    "hardware_requests.handover_views::IssueRequestView.post": ("hardware_requests.handover_workflow::issue_request", "http"),
    "hardware_requests.kiosk_online_commands::_reviewed_issue": ("hardware_requests.handover_workflow::issue_request", "kiosk"),
    "operations.management.commands._showcase_requests::RequestSeeder.issue": ("hardware_requests.handover_workflow::issue_request", "command"),
    "hardware_requests.handover_views::ReturnRequestView.post": ("hardware_requests.return_workflow::return_items", "http"),
    "hardware_requests.kiosk_online_commands::_reviewed_return": ("hardware_requests.return_workflow::return_items", "kiosk"),
    "operations.management.commands._showcase_requests::RequestSeeder.give_back": ("hardware_requests.return_workflow::return_items", "command"),
    "hardware_requests.direct_loan_views::DirectLoanListCreateView.post": ("hardware_requests.direct_loan_workflow::issue_direct_loan", "http"),
    "hardware_requests.kiosk_online_commands::_direct_handout": ("hardware_requests.direct_loan_workflow::issue_direct_loan", "kiosk"),
    "hardware_requests.direct_loan_views::DirectLoanReturnView.post": ("hardware_requests.direct_loan_returns::return_direct_loan", "http"),
    "hardware_requests.kiosk_online_commands::_direct_return": ("hardware_requests.direct_loan_returns::return_direct_loan", "kiosk"),
    "hardware_requests.self_checkout_views::PublicToolCheckoutView.post": ("hardware_requests.self_checkout_issue::checkout_tool", "http"),
    "devices.services_adapter_kiosk::issue": ("hardware_requests.self_checkout_issue::checkout_tool", "device"),
    "hardware_requests.self_checkout_views::PublicToolReturnView.post": ("hardware_requests.self_checkout_returns::return_tool", "http"),
    "devices.services_adapter_kiosk::return_": ("hardware_requests.self_checkout_returns::return_tool", "device"),
    "operations.views_problem_reports::ProblemReportResolveView.post": ("hardware_requests.problem_report_workflow::triage_problem_report", "http"),
    "operations.views_problem_reports::ProblemReportTriageView.post": ("hardware_requests.problem_report_workflow::triage_problem_report", "http"),
}
# Barrels that re-export consumers; a call through them reaches the consumer.
BARRELS = ("apps.hardware_requests.workflow", "apps.hardware_requests.self_checkout_workflow",
           "apps.hardware_requests.direct_loan_workflow")
