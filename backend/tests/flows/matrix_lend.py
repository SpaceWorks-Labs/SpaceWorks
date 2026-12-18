"""FLOW-LEND (decisions 1120/1123/1138/1139): inventory, hardware_requests, boxes, evidence, operations, procurement.

Every state-changing route of these modules is registered here, with the object state it must be tested in, the
role-family and foreign-id proofs, or a reviewed N/A reason. A cell that has no honest proof yet is left UNCOVERED so
the guard's gap report is the work list (see handover/reports/FLOW-AUDIT-1.0.0-LEND.md for the open cells).
"""
from __future__ import annotations

from .matrix_kit import E

# ---- object state tuples (mirror tests/flows/states.py) ---------------------------------------------------------
HR = ("draft", "pending_approval", "rejected", "accepted", "issued", "partially_returned", "returned",
      "closed_with_issue", "cancelled", "expired")
PROD = ("in_stock", "reserved", "issued", "partially_returned", "damaged", "lost", "needs_fix", "archived",
        "individual_no_units", "consumable", "hidden_from_public", "has_open_requests")
ASSET = ("available", "reserved", "issued", "damaged", "lost", "retired", "maintenance")
SESSION = ("draft", "counting", "completed", "approved", "applied", "cancelled")
BATCH = ("draft", "printed", "archived")
WAIT = ("waiting", "offered", "claimed", "fulfilled", "lapsed", "cancelled")
QR = ("active", "revoked", "external_source")
PHOTO = ("legacy_unknown", "unconsumed", "consumed", "retention_expired")
TOBUY = ("requested", "approved", "ordered", "received", "cancelled")
GEN = ("live", "closed_or_archived")


def _all(nodes, states):
    return {s: list(nodes) for s in states}


def _na(reason, states):
    return {s: reason for s in states}


_CREATE = "Creation: the object does not exist before this call, so there is no prior state to edit."
_PATH_TEN = "Collection route: the makerspace comes from the path and a foreign space is the same 404 as an unknown one."
_PREVIEW = "A preview reads the posted selection only and writes nothing."
_STATELESS = "The route holds no object state of its own."

# ---- shared evidence --------------------------------------------------------------------------------------------
_L = "tests/inventory/test_flow_lend_core.py::"
_G2 = "tests/inventory/test_gap_lend2_states.py::"
_G2K = "tests/inventory/test_gap_lend2_kits.py::"
_G2R = "tests/hardware_requests/test_gap_lend2_return.py::"
_G2P = "tests/procurement/test_gap_lend2_printing.py::"
_G2I = "tests/admin_api/test_gap_lend2_images_legal.py::"
_IS = "tests/inventory/test_flow_lend_states.py::"
_HS = "tests/hardware_requests/test_flow_lend_states.py::"
_T = "tests/operations/test_transfer_census_cx9_wp1r3d.py::"
_P = "tests/test_problem_report_triage.py::"
_FG = "tests/inventory/test_product_edit_states_flowguard.py::"
_FQ = "tests/inventory/test_qr_edit_states_flowguard.py::"
_FIX = _L + "test_count_based_fix_shelf_actions_refuse_an_individually_tracked_item"
_MOVES = "the route only moves available/needs-fix counts (or credits available); this state's bucket is untouched, and an overdraw is refused by the availability module"
_CEN = "tests/hardware_requests/test_state_census_cx9_wp1r3b.py::test_every_row_command_enforces_state_and_exact_stock_evidence_audit"
_SWEEP = _HS + "test_a_staff_route_acts_only_in_its_allowed_statuses_and_refuses_the_rest_without_writing"
_CMD = "tests/hardware_requests/test_command_roles_cx9_wp1r3b.py::"
_CMD_ROLES = _CMD + "test_every_staff_command_enforces_exact_role_union_and_audit"
_CMD_TEN = _CMD + "test_every_staff_command_checks_tenant_and_active_status_before_switches"
_INVF = "tests/inventory/test_tracking_conversion_invflows.py::"
_ROLEMX = "tests/inventory/test_edit_role_matrix_invflows.py::test_every_catalogue_role_gets_exactly_its_authority"
_FOREIGN_MX = "tests/inventory/test_edit_role_matrix_invflows.py::test_an_inventory_manager_of_another_space_gets_404_for_objects_outside_its_scope"
_QRROLES = "tests/inventory/test_cross_audit_qr_roles_cx9_wp1.py::test_qr_methods_and_unit_writers_enforce_each_roles_exact_action"
_QRTEN = "tests/inventory/test_qr_census_cx9_wp1r3c.py::test_every_qr_operation_conceals_another_tenants_subject"
_ST = "tests/operations/test_stocktake_states_cx9_wp1r3a.py::test_every_state_changing_route_against_every_real_session_status"
_STR = "tests/operations/test_stocktake_roles_cx9_wp1r3a.py::"
_STR_ROLES = [_STR + "test_every_stocktake_route_has_real_switch_and_workflow_role_proofs",
              _STR + "test_every_discipline_method_for_every_registered_role_has_exact_effect_or_refusal"]
_STR_TEN = [_STR + "test_all_stocktake_methods_check_standing_before_each_switch_state"]
_BATCHES = "tests/operations/test_qr_batch_census_cx9_wp1r3c.py::test_all_batch_consumers_have_exact_effects_in_every_saved_state"
_BATCH_ROLES = "tests/operations/test_cross_audit_qr_batches_cx9_wp1.py::test_batch_methods_have_exact_role_authority_and_no_denied_effect"
_BATCH_TEN = "tests/operations/test_cross_audit_qr_batches_cx9_wp1.py::test_batch_item_cannot_reference_a_foreign_qr_even_for_a_local_inventory_manager"
_CONT = "tests/operations/test_cross_audit_containers_cx9_wp1.py::"
_PROC = "tests/procurement/test_procurement_role_conditions_246.py::"
_RET = "tests/evidence/test_mod1b_retention_routes.py::"
_EVAUTH = "tests/evidence/test_route_authority_cx9_wp1r3b.py::"
_DEPTH = "tests/hardware_requests/test_mod1b_loan_depth_routes.py::"
_SCR = "tests/hardware_requests/test_self_checkout_routes_cx11b_g4.py::"
_KIOSK = "tests/hardware_requests/test_kiosk_online.py::"
_KREPLAY = "tests/hardware_requests/test_kiosk_replay.py::"
_DL = "tests/test_admin_direct_loans.py::"
_IMP = "tests/inventory/test_import_census_cx9_wp1r3d.py::"
_HAND = "tests/hardware_requests/test_handover_role_conditions_246.py::"
_CAT = "tests/test_admin_categories.py::"
_QRAPI = "tests/test_qr_api.py::"
_EXT = "tests/test_external_qr.py::"
_RS = "tests/operations/test_report_schedules.py::"
_SV = "tests/operations/test_saved_views.py::"
_SRV = "tests/operations/test_saved_report_views.py::"

# Workflow commands over HTTP: the state sweep (all 10 request statuses) + the service-level census.
_CMDS = ("request-accept", "request-reject", "request-assign-box", "request-issue", "request-return-due",
         "request-return", "guest-admin-request-return", "staff-request-cancel", "staff-loan-renew")


def _command(name):
    return (name, "POST"), E("HardwareRequest", states=_all([_SWEEP, _CEN], HR), roles=[_CMD_ROLES], tenancy=[_CMD_TEN])


def _creation(obj, states, roles=None, tenancy=None, seen=None, role_na=None):
    na = _na(_CREATE, states)
    if tenancy is None:
        na["tenancy"] = _PATH_TEN
    if roles is None:
        na["roles"] = role_na or "Public or self-service route: authority is the signed-in member, not a staff role."
    return E(obj, na=na, roles=roles, tenancy=tenancy, seen=seen)


EDIT_FLOW_MATRIX = {
    # ---------------------------------------------------------------- quantity and unit moves (decision 1138 round)
    ("admin-needs-fix-action", "POST"): E(
        "InventoryProduct",
        states={"in_stock": [_L + "test_count_based_fix_shelf_still_works_for_a_quantity_item"],
                "needs_fix": [_FIX], "individual_no_units": [_FIX]},
        na={s: _MOVES for s in ("reserved", "issued", "partially_returned", "damaged", "lost", "archived",
                                "consumable", "hidden_from_public", "has_open_requests")},
        roles=[_L + "test_fix_shelf_count_action_roles_and_tenancy"],
        tenancy=[_L + "test_fix_shelf_count_action_roles_and_tenancy"]),
    ("admin-inventory-asset-fix-status", "POST"): E(
        "InventoryAsset",
        states={"available": [_L + "test_shelving_a_unit_keeps_the_hold_of_an_accepted_request_and_refuses_the_last_held_unit"],
                "issued": ["tests/test_handover_broken_reject.py::test_individual_asset_fix_rejects_issued_asset"],
                "maintenance": ["tests/test_handover_broken_reject.py::test_individual_asset_can_move_to_fix_and_back"],
                "damaged": [_L + "test_unit_fix_shelf_accepts_only_available_or_damaged_units"],
                "lost": [_L + "test_unit_fix_shelf_accepts_only_available_or_damaged_units"],
                "retired": [_L + "test_unit_fix_shelf_accepts_only_available_or_damaged_units"]},
        na={"reserved": "No code sets the RESERVED unit status (reservations are bucket-held); the held-unit case is tested under available."},
        roles=[_ROLEMX], tenancy=[_FOREIGN_MX]),
    ("stock-transfers", "POST"): E(
        "InventoryAsset",
        states={s: [_T + "test_every_serialized_asset_status_pair_uses_availability_buckets"] for s in ASSET},
        roles=[_T + "test_transfer_resolver_targets_states_and_existing_role_matrix_cannot_drift"],
        na={"tenancy": "Collection create scoped by the path makerspace; foreign line targets are refused in test_each_line_target_rolls_back_an_earlier_successful_line."}),
    ("problem-report-triage", "POST"): E(
        "generic",
        states={"live": [_L + "test_a_missing_problem_report_marks_an_individual_unit_lost_like_the_quantity_path"],
                "closed_or_archived": [_P + "test_individual_tracked_triage_flips_returned_asset_status"]},
        roles=[_P + "test_triage_rbac_wrong_role_403_and_cross_tenant_404"],
        tenancy=[_P + "test_triage_rbac_wrong_role_403_and_cross_tenant_404"]),
    ("problem-report-resolve", "POST"): E(
        "generic",
        states={"live": ["tests/operations/test_problem_routes_cx11b_g4.py::test_problem_route_reads_or_resolves_the_exact_seeded_report"],
                "closed_or_archived": ["tests/operations/test_fix955_problem_report_refusals.py::test_standing_without_the_action_is_403_when_the_module_is_on"]},
        roles=["tests/operations/test_fix955_problem_report_refusals.py::test_standing_without_the_action_is_403_when_the_module_is_on"],
        tenancy=["tests/operations/test_fix955_problem_report_refusals.py::test_no_standing_is_404"]),
    ("to-buy-move-to-inventory", "POST"): E(
        "InventoryProduct",
        states={"in_stock": ["tests/test_procurement_move_to_inventory.py::test_move_to_inventory_topup_existing_product_records_adjustment"],
                "archived": [_L + "test_procurement_topup_into_an_archived_item_is_refused"],
                "individual_no_units": [_L + "test_procurement_topup_of_an_individual_item_creates_units_not_a_bare_bucket_credit"]},
        na={s: _MOVES for s in ("reserved", "issued", "partially_returned", "damaged", "lost", "needs_fix",
                                "consumable", "hidden_from_public", "has_open_requests")},
        roles=[_PROC + "test_hardware_rows_are_visible_and_writable_only_with_a_hardware_action"],
        tenancy=[_PROC + "test_another_spaces_manager_and_anonymous_cannot_see_or_move_items"]),
    ("admin-inventory-adjust-quantity", "POST"): E(
        "InventoryProduct", states=_all([_IS + "test_quantity_adjustment_never_moves_held_buckets_and_never_goes_negative_in_any_state"], PROD),
        roles=["tests/inventory/test_inventory_role_conditions_246.py::test_list_create_and_adjust_follow_view_and_edit_inventory"],
        tenancy=["tests/inventory/test_inventory_role_conditions_246.py::test_another_spaces_product_is_404_for_read_edit_and_adjust_and_anonymous_is_refused"]),
    ("admin-inventory-convert-tracking", "POST"): E(
        "InventoryProduct",
        states={"in_stock": [_INVF + "test_quantity_to_individual_creates_exactly_total_units_and_audits"],
                **_all([_INVF + "test_quantity_to_individual_is_refused_for_every_unavailable_bucket"],
                       ("reserved", "issued", "partially_returned", "damaged", "lost", "needs_fix")),
                "consumable": [_INVF + "test_quantity_to_individual_is_refused_for_consumables"],
                "individual_no_units": [_INVF + "test_individual_with_stock_but_no_units_converts_back_keeping_its_counts"],
                "has_open_requests": [_INVF + "test_quantity_to_individual_is_refused_inside_open_flows"],
                "archived": [_G2 + "test_an_archived_item_converts_both_ways_audited_and_stays_archived",
                             _G2 + "test_an_archived_item_still_refuses_a_blocked_or_pointless_conversion_with_the_exact_code"]},
        na={"hidden_from_public": "Public visibility is not read by the conversion; only buckets, units and open flows decide."},
        roles=[_ROLEMX], tenancy=[_FOREIGN_MX]),
    ("admin-inventory-detail", "PATCH"): E(
        "InventoryProduct",
        states={**_all([_FG + "test_a_rename_succeeds_in_every_state_audits_and_never_moves_a_bucket",
                        _FG + "test_archiving_follows_what_still_uses_the_item"], PROD),
                "consumable": [_FG + "test_a_rename_succeeds_in_every_state_audits_and_never_moves_a_bucket",
                               _L + "test_is_consumable_cannot_be_toggled_while_stock_is_issued_or_reserved",
                               _L + "test_is_consumable_can_be_toggled_when_nothing_is_out"]},
        roles=[_FG + "test_a_member_without_edit_authority_is_refused_in_every_state", _ROLEMX],
        tenancy=[_FG + "test_a_manager_of_another_space_gets_the_same_404_in_every_state_and_changes_nothing"]),
    ("admin-inventory", "POST"): _creation(
        "InventoryProduct", PROD,
        roles=["tests/inventory/test_inventory_role_conditions_246.py::test_list_create_and_adjust_follow_view_and_edit_inventory"]),
    ("admin-inventory-asset-detail", "PATCH"): E(
        "InventoryAsset",
        states=_all(["tests/inventory/test_asset_routes_cx9_wp1r3a.py::test_unit_edit_admission_enumerates_every_real_asset_status"], ASSET),
        roles=["tests/inventory/test_asset_routes_cx9_wp1r3a.py::test_every_unit_method_for_every_registered_role"],
        tenancy=["tests/test_inventory_asset_editor.py::test_patch_hides_cross_tenant_asset"]),
    ("admin-categories", "POST"): _creation(
        "Category", ("empty", "has_products", "archived"),
        roles=[_CAT + "test_guest_admin_cannot_create_category"]),
    ("admin-category-detail", "PATCH"): E(
        "Category",
        states={"empty": [_CAT + "test_inventory_manager_can_create_patch_and_delete_category"],
                "has_products": [_CAT + "test_product_create_and_patch_accept_same_makerspace_category"]},
        na={"archived": "A category has no archived state: it is deleted, which detaches its products (see the DELETE entry)."},
        roles=[_CAT + "test_guest_admin_patch_in_tenant_is_forbidden_not_hidden"],
        tenancy=[_CAT + "test_out_of_tenant_category_detail_is_not_found"]),
    ("admin-category-detail", "DELETE"): E(
        "Category",
        states={"empty": [_CAT + "test_inventory_manager_can_create_patch_and_delete_category"],
                "has_products": [_CAT + "test_delete_category_detaches_products_and_records_count"]},
        na={"archived": "A category has no archived state: deleting it is the only removal."},
        roles=[_CAT + "test_guest_admin_patch_in_tenant_is_forbidden_not_hidden"],
        tenancy=[_CAT + "test_out_of_tenant_category_detail_is_not_found"]),
    ("inventory-import-apply", "POST"): E(
        "InventoryProduct", states=_all([_IS + "test_a_re_import_updates_descriptive_fields_but_never_the_stock_buckets_in_any_state"], PROD),
        roles=[_IMP + "test_every_import_operation_every_builtin_role"],
        tenancy=[_IMP + "test_every_import_operation_foreign_scope_before_switch_disclosure"]),
    ("inventory-import-preview", "POST"): E(
        "InventoryProduct", na=_na(_PREVIEW, PROD),
        roles=[_IMP + "test_every_import_operation_every_builtin_role"],
        tenancy=[_IMP + "test_every_import_operation_foreign_scope_before_switch_disclosure"]),
    ("inventory-import-jobs", "POST"): E(
        "InventoryProduct", na=_na("Enqueues an import job; item states are only touched when the job applies (inventory-import-apply).", PROD),
        roles=[_IMP + "test_every_import_operation_every_builtin_role"],
        tenancy=[_IMP + "test_every_import_operation_foreign_scope_before_switch_disclosure"]),
    ("inventory-import-sheet", "POST"): E(
        "InventoryProduct", na=_na("Reads a sheet into rows for the preview; it writes no item.", PROD),
        roles=[_IMP + "test_every_import_operation_every_builtin_role"],
        tenancy=[_IMP + "test_every_import_operation_foreign_scope_before_switch_disclosure"]),
    ("asset-generate", "POST"): E(
        "InventoryProduct", states=_all([_IS + "test_unit_generation_creates_units_only_for_an_individual_item_and_never_touches_a_quantity_item"], PROD),
        roles=[_QRROLES], tenancy=[_QRTEN]),
    ("asset-qr", "POST"): E(
        "InventoryAsset", states=_all(["tests/inventory/test_flow_lend_qr.py::test_creating_a_unit_qr_is_idempotent_audited_once_and_never_moves_the_unit_or_a_bucket"], ASSET),
        roles=[_QRROLES], tenancy=[_QRTEN]),
    ("admin-consumable-use", "POST"): E(
        "InventoryProduct",
        states={"consumable": ["tests/inventory/test_consumables_unified.py::test_members_cannot_list_and_use_logs_through_availability",
                               "tests/inventory/test_consumable_routes_cx11b_g4.py::test_inventory_supply_route_effect_and_retention"]},
        na={s: "Consumable use applies only to a consumable item; the route refuses every other item before any write." for s in PROD if s != "consumable"},
        roles=["tests/inventory/test_consumables_unified.py::test_members_cannot_list_and_use_logs_through_availability"],
        tenancy=["tests/inventory/test_consumable_client_boundary.py::test_session_null_source_is_not_legacy_use"]),
    ("admin-reorder-draft", "POST"): E(
        "InventoryProduct", na=_na("Creates a to-buy draft from the reorder suggestion; it reads stock and never edits an item.", PROD),
        roles=["tests/test_inventory_reorder.py::test_reorder_refuses_foreign_makerspace_and_module_off"],
        tenancy=["tests/test_inventory_reorder.py::test_reorder_refuses_foreign_makerspace_and_module_off"]),
    # ---------------------------------------------------------------- request and loan workflow
    **dict(_command(n) for n in _CMDS),
    ("member-request-withdraw", "POST"): E(
        "HardwareRequest", states=_all([_HS + "test_member_withdraw_route_acts_only_on_a_pending_or_accepted_request"], HR),
        roles=["tests/hardware_requests/test_new_states.py::test_member_withdraw_needs_the_switch_and_ownership"],
        tenancy=[_DEPTH + "test_cancel_and_withdraw_never_cross_tenants"]),
    ("member-loan-renew", "POST"): E(
        "HardwareRequest", states=_all([_HS + "test_member_renew_route_acts_only_on_a_live_loan"], HR),
        roles=["tests/hardware_requests/test_loan_renewal_conditions_246.py::test_a_member_cannot_renew_someone_elses_loan_or_use_another_space"],
        tenancy=["tests/hardware_requests/test_loan_renewals.py::test_other_members_and_other_tenants_cannot_renew"]),
    ("request-submit", "POST"): _creation(
        "HardwareRequest", HR, seen=["tests/hardware_requests/test_submit_routes_cx11b_g4.py::test_request_creation_has_a_real_pending_row_items_and_receipt"],
        role_na="Public route that needs an authenticated member (IsAuthenticated); the requester is that account, there is no staff role gate."),
    ("contextual-request-self", "POST"): _creation(
        "HardwareRequest", HR, roles=["tests/hardware_requests/test_contextual_equipment_account_surface.py::test_verified_session_delegate_can_propose_without_inventory_authority"]),
    ("contextual-request-staff", "POST"): _creation(
        "HardwareRequest", HR, roles=["tests/hardware_requests/test_contextual_equipment_real_authority.py::test_event_registration_delegate_can_propose_but_cannot_accept_or_issue"],
        tenancy=["tests/hardware_requests/test_contextual_equipment_real_authority.py::test_booking_reservation_delegate_can_propose_but_cannot_accept"]),
    ("request-contact-code", "POST"): _creation(
        "HardwareRequest", HR, seen=["tests/hardware_requests/test_contact_code_routes_cx11b_g4.py::test_contact_code_route_restores_the_real_scoped_challenge"],
        role_na="Public route: it sends a one-time code to the contact the requester typed; there is no staff role gate."),
    ("staff-kit-preview", "POST"): E(
        "HardwareRequest", na=_na(_PREVIEW, HR),
        roles=["tests/hardware_requests/test_mod1b_kit_preview_routes.py::test_a_role_without_handover_authority_is_refused_with_403"],
        tenancy=["tests/hardware_requests/test_mod1b_kit_preview_routes.py::test_another_makerspaces_staff_and_request_are_404_and_nothing_leaks"]),
    ("public-tool-checklist", "POST"): E(
        "HardwareRequest", na=_na(_PREVIEW, HR) | {"roles": "Member self-service preview: authority is the signed-in member.",
                                                    "tenancy": "A foreign request is the same 404 as a missing one (test_another_makerspaces_staff_and_request_are_404_and_nothing_leaks)."}),
    ("admin-loan-reservation-policy", "PUT"): E(
        "generic",
        states={"live": [_DEPTH + "test_a_change_is_audited_once_and_a_repeat_of_the_same_values_is_silent"],
                "closed_or_archived": [_DEPTH + "test_the_policy_reads_its_defaults_without_creating_a_row"]},
        roles=[_DEPTH + "test_the_policy_is_refused_across_tenants_roles_and_when_signed_out"],
        tenancy=[_DEPTH + "test_the_policy_is_refused_across_tenants_roles_and_when_signed_out"]),
    ("member-loan-waitlist", "POST"): _creation(
        "LoanWaitlistEntry", WAIT,
        roles=[_DEPTH + "test_a_restricted_account_cannot_join_and_nothing_is_written"],
        tenancy=[_DEPTH + "test_an_available_consumable_archived_private_or_foreign_item_cannot_be_waitlisted"]),
    ("member-loan-waitlist-leave", "POST"): E(
        "LoanWaitlistEntry", states=_all([_HS + "test_leaving_a_waitlist_acts_only_on_a_waiting_or_offered_entry_and_releases_its_hold"], WAIT),
        roles=[_DEPTH + "test_joining_is_audited_once_and_a_second_join_or_a_double_click_adds_nothing"],
        tenancy=[_DEPTH + "test_cancel_and_withdraw_never_cross_tenants"]),
    ("direct-loans", "POST"): E(
        "InventoryProduct",
        states={**_all([_IS + "test_a_direct_handout_takes_only_available_stock_of_a_lendable_item"],
                       ("in_stock", "reserved", "issued", "damaged", "lost", "needs_fix", "hidden_from_public",
                        "archived", "consumable", "individual_no_units")),
                },
        na={"partially_returned": "At product level a partly returned loan is just stock in the issued bucket: the same cell as 'issued'.",
            "has_open_requests": "An open request holds stock only through the reserved bucket (the 'reserved' cell); a pending one holds nothing."},
        roles=[_HAND + "test_direct_handout_follows_issue_direct_loan"],
        tenancy=[_HAND + "test_direct_handout_cannot_issue_more_than_stock_or_use_another_spaces_product"]),
    ("direct-loan-return", "POST"): E(
        "DirectLoan",
        states={"issued": [_DL + "test_admin_direct_manual_handout_and_return_logs_product"],
                "returned": [_DL + "test_direct_return_rejects_already_returned_loan"],
                "closed_with_issue": [_DL + "test_direct_return_damaged_routes_to_buckets_and_accountability"]},
        na={"partially_returned": "A direct handout is returned whole: partial resolutions are refused (test_direct_return_rejects_partial_resolution).",
            "overdue": "Overdue is derived from the due date, not a status: a late direct loan returns through the same code path as 'issued'."},
        roles=["tests/hardware_requests/test_cross_audit_roles_cx9_wp1.py::test_ten_roles_get_exact_desk_results_and_refusals_write_nothing"],
        tenancy=[_DL + "test_direct_return_hides_cross_tenant_and_missing_loan_ids"]),
    ("public-tool-checkout", "POST"): E(
        "InventoryProduct",
        states=_all([_HS + "test_public_tool_checkout_lends_only_available_stock_of_an_enabled_lendable_item"],
                    ("in_stock", "reserved", "issued", "damaged", "lost", "needs_fix", "archived", "consumable",
                     "hidden_from_public", "individual_no_units")),
        na={"partially_returned": "At product level a partly returned loan is just stock in the issued bucket: the same cell as 'issued'.",
            "has_open_requests": "An open request holds stock only through the reserved bucket (the 'reserved' cell); a pending one holds nothing.",
            "tenancy": "The makerspace comes from the public slug path; a foreign space's payload is the same refusal as an unknown one."},
        roles=[_SCR + "test_self_checkout_route_performs_the_physical_evidence_workflow"]),
    ("public-tool-return", "POST"): E(
        "DirectLoan",
        states={"issued": [_SCR + "test_self_checkout_route_performs_the_physical_evidence_workflow"],
                "returned": ["tests/hardware_requests/test_fix840_return_parity.py::test_second_return_of_the_same_asset_is_refused_and_changes_nothing"],
                "closed_with_issue": [_G2R + "test_a_loan_closed_with_issue_by_staff_cannot_be_returned_again_through_the_public_route"]},
        na={"partially_returned": "A self-checkout loan is returned whole by its QR, so a partial state cannot occur.",
            "overdue": "Overdue is derived from the due date, not a status: a late loan returns through the same code path as 'issued'.",
            "tenancy": "The makerspace comes from the public slug path; a foreign space's payload is the same refusal as an unknown one."},
        roles=[_SCR + "test_self_checkout_route_performs_the_physical_evidence_workflow"]),
    ("public-tool-evidence-url", "POST"): E(
        "HardwareRequest", na=_na("Presigns an upload for a new evidence photo; the request is not edited.", HR)
        | {"tenancy": "The makerspace comes from the public slug path; a foreign space is the same 404."},
        roles=[_SCR + "test_self_checkout_route_performs_the_physical_evidence_workflow"],
        seen=["tests/evidence/test_required_evidence_limits_cx7_p5.py::test_self_checkout_presign_uses_the_same_durable_reservation"]),
    ("admin-kiosk-replay-resolve", "POST"): E(
        "HardwareRequest", na=_na("Resolves a failed kiosk replay row (the replay record), never a request status; the request moves only through a fresh workflow command.", HR),
        seen=["tests/hardware_requests/test_kiosk_replay_recovery.py::test_successful_fresh_workflow_replacement_links_once_and_rejects_second_resolution"],
        roles=["tests/hardware_requests/test_kiosk_replay_recovery_scope.py::test_revoked_current_authority_cannot_review"],
        tenancy=["tests/hardware_requests/test_kiosk_replay_recovery_scope.py::test_cross_tenant_detail_resolve_and_origin_are_refused"]),
    ("kiosk-replay-prepare", "POST"): E(
        "HardwareRequest", na=_na("Stores a signed replay command; the request changes only when the replay executes.", HR),
        roles=[_KREPLAY + "test_live_revocation_prevents_domain_effect"],
        tenancy=[_KREPLAY + "test_tenant_reference_and_model_identity_guards"]),
    ("kiosk-replay-execute", "POST"): E(
        "HardwareRequest",
        states={**_all([_CEN], HR),  # a replay drives workflow.issue_request / return_items; the census proves every status
                "accepted": [_KREPLAY + "test_reviewed_issue_and_return_commit_with_replay_results"],
                "issued": [_KREPLAY + "test_reviewed_issue_and_return_commit_with_replay_results"]},
        roles=[_KREPLAY + "test_permission_is_checked_again_after_s3_and_before_domain_commit"],
        tenancy=[_KREPLAY + "test_tenant_reference_and_model_identity_guards"]),
    ("kiosk-station-command-online", "POST"): E(
        "HardwareRequest",
        states={**_all([_CEN], HR),  # station commands delegate to the workflow module; the census proves every status
                "accepted": [_KIOSK + "test_assign_box_delegates_to_the_workflow_and_derives_tenant_from_station"]},
        roles=[_KIOSK + "test_scanner_station_cannot_run_handover_commands"],
        tenancy=[_KIOSK + "test_resolve_qr_is_scoped_to_the_station_tenant_and_audited_as_the_user"]),
    ("kiosk-station-evidence-prepare", "POST"): E(
        "HardwareRequest", na=_na("Presigns an evidence upload for a station command; the request is not edited.", HR),
        roles=[_KIOSK + "test_scanner_station_cannot_run_handover_commands"],
        tenancy=[_KIOSK + "test_resolve_qr_is_scoped_to_the_station_tenant_and_audited_as_the_user"]),
    ("kiosk-station-work-package", "POST"): E(
        "HardwareRequest", na=_na("Builds a read-only work package for the station; it writes no request.", HR),
        roles=[_KIOSK + "test_scanner_station_cannot_run_handover_commands"],
        tenancy=[_KIOSK + "test_work_package_is_minimal_tenant_scoped_and_audited"]),
    ("cron-return-reminders", "POST"): E(
        "DirectLoan", na={**_na("Sends reminder notices only; no loan or bucket changes.", ("issued", "partially_returned", "returned", "overdue", "closed_with_issue")),
            "roles": "Internal cron route authenticated by the cron secret: there is no request actor and no role family.",
            "tenancy": "It fans out across every space by design (test_frozen_tenant_does_not_stop_return_reminder_fanout)."},
        seen=["tests/hardware_requests/test_cron_routes_cx11b_g4.py::test_return_reminder_cron_preserves_due_loan_off_and_queues_it_after_restore"]),
    # ---------------------------------------------------------------- kits
    **{(k, "POST"): E(
        "generic", states={"live": ["tests/inventory/test_kit_routes_cx11b_g4.py::test_staff_kit_route_effect_and_retention"], **extra},
        na=na, roles=[_G2K + "test_every_catalogue_role_gets_exactly_its_authority_on_every_kit_write",
                      _G2K + "test_anonymous_is_refused_on_every_kit_write_and_nothing_changes"],
        tenancy=["tests/inventory/test_kit_routes_cx11b_g4.py::test_staff_kit_route_effect_and_retention"])
       for k, extra, na in (
           ("equipment-kit-list", {}, {"closed_or_archived": _CREATE}),
           ("equipment-kit-version", {"closed_or_archived": [_G2K + "test_a_new_version_of_an_archived_kit_is_kept_and_the_kit_stays_archived"]}, {}),
           ("equipment-kit-publication", {"closed_or_archived": [_G2K + "test_publishing_an_archived_kit_flags_it_but_it_stays_archived_and_hidden"]}, {}),
           ("equipment-kit-archive", {"closed_or_archived": [_G2K + "test_archiving_twice_is_idempotent_and_restoring_advances_the_revision_once"]}, {}))},
    # ---------------------------------------------------------------- QR and boxes
    ("qr-revoke", "POST"): E(
        "QrCode", states=_all([_FQ + "test_revoking_is_one_way_typed_and_audited"], QR),
        roles=[_QRROLES], tenancy=[_FQ + "test_another_spaces_manager_gets_404_and_a_member_is_refused_in_every_state"]),
    ("qr-rebind-target", "POST"): E(
        "QrCode", states=_all([_FQ + "test_rebinding_needs_an_active_code_and_never_changes_a_revoked_one"], QR),
        roles=[_QRROLES], tenancy=[_FQ + "test_another_spaces_manager_gets_404_and_a_member_is_refused_in_every_state"]),
    ("qr-resolve", "POST"): E(
        "QrCode",
        states={"active": [_EXT + "test_link_existing_item_and_asset_unit_then_resolve_by_raw_value"],
                "revoked": [_EXT + "test_revoked_code_never_relinks_and_stops_resolving"],
                "external_source": [_EXT + "test_scan_surfaces_resolve_external_labels_inside_their_makerspace"]},
        roles=[_QRAPI + "test_suspended_staff_cannot_resolve_qr"], tenancy=[_QRAPI + "test_qr_resolve_and_scan_hide_foreign_payloads"]),
    ("qr-scan", "POST"): E(
        "QrCode",
        states={"active": [_QRAPI + "test_admin_can_create_scan_and_revoke_box_qr"],
                "revoked": ["tests/inventory/test_flow_lend_qr.py::test_scanning_a_revoked_label_is_a_404_and_records_no_scan"],
                "external_source": [_EXT + "test_scan_surfaces_resolve_external_labels_inside_their_makerspace"]},
        roles=[_QRAPI + "test_suspended_staff_cannot_resolve_qr"], tenancy=[_QRAPI + "test_qr_scan_rejects_cross_makerspace_request"]),
    ("qr-external-assign", "POST"): E(
        "QrCode",
        states={"active": [_EXT + "test_item_with_an_active_qr_keeps_it"],
                "revoked": [_EXT + "test_revoked_code_never_relinks_and_stops_resolving"],
                "external_source": ["tests/inventory/test_external_qr_census_cx9_wp1r3c.py::test_each_external_selector_has_exact_authority_rows_audits_and_replay"]},
        roles=[_EXT + "test_permissions_require_manage_qr_and_edit_inventory_to_create"],
        tenancy=[_EXT + "test_same_value_in_another_makerspace_is_a_separate_invisible_label"]),
    **{(k, "POST"): _creation("QrCode", QR,
                              roles=[_QRAPI + "test_guest_admin_cannot_manage_qr", _QRAPI + "test_suspended_qr_manager_cannot_manage_qr"],
                              tenancy=[_QRAPI + "test_qr_actions_hide_foreign_and_non_manageable_qr_ids"])
       for k in ("qr-boxes", "qr-containers", "qr-tools")},
    # ---------------------------------------------------------------- evidence
    ("evidence-upload-url", "POST"): E(
        "EvidencePhoto", na=_na("Creates a NEW unconsumed presign; an existing photo row is immutable and is never edited.", PHOTO),
        roles=[_HAND + "test_evidence_upload_url_follows_upload_evidence"],
        tenancy=[_EVAUTH + "test_every_evidence_method_conceals_foreign_tenant_before_storage"]),
    ("evidence-retention-policy", "PATCH"): E(
        "generic",
        states={"live": [_RET + "test_retention_days_accept_both_boundaries_and_audit_once_each"],
                "closed_or_archived": [_RET + "test_a_repeated_identical_patch_keeps_one_row_and_a_default_patch_removes_it"]},
        roles=[_RET + "test_roles_below_manage_makerspace_are_refused_with_403_and_nothing_changes"],
        tenancy=[_RET + "test_another_makerspaces_manager_gets_404_on_every_retention_route"]),
    ("evidence-retention-preview", "POST"): E(
        "generic",
        states={"live": [_RET + "test_preview_limit_boundaries_are_accepted_and_the_preview_writes_nothing"]},
        na={"closed_or_archived": _PREVIEW},
        roles=[_RET + "test_roles_below_manage_makerspace_are_refused_with_403_and_nothing_changes"],
        tenancy=[_RET + "test_another_makerspaces_manager_gets_404_on_every_retention_route"]),
    # ---------------------------------------------------------------- stocktake
    **{(k, "POST"): E(
        "StocktakeSession", states=_all([_ST, "tests/operations/test_cross_audit_stocktake_cx9_wp1.py::test_stocktake_forbidden_state_has_exact_validation_body_and_no_write"], SESSION),
        roles=_STR_ROLES, tenancy=_STR_TEN)
       for k in ("stocktake-complete", "stocktake-approve", "stocktake-apply-adjustments", "stocktake-count-lines")},
    ("stocktake-resolve-scan", "POST"): E(
        "StocktakeSession", states=_all(["tests/operations/test_stocktake_states_cx9_wp1r3a.py::test_asset_count_census_refuses_every_unstocktakeable_status_without_lines"], SESSION),
        roles=_STR_ROLES, tenancy=_STR_TEN),
    ("stocktakes", "POST"): _creation("StocktakeSession", SESSION, roles=_STR_ROLES,
                                      seen=["tests/operations/test_flow_lend_stocktake.py::test_a_real_surplus_is_added_to_available_only"]),
    ("stocktake-policy", "PUT"): E(
        "generic", states={"live": ["tests/operations/test_stocktake_discipline.py::test_legacy_defaults_and_feature_off_remain_approval_only"]},
        na={"closed_or_archived": "A policy is one row per space with defaults; it has no archived state."},
        roles=_STR_ROLES, tenancy=_STR_TEN),
    ("stocktake-schedules", "POST"): _creation("generic", GEN, roles=_STR_ROLES,
                                               tenancy=["tests/operations/test_stocktake_discipline.py::test_schedule_api_rejects_zero_interval_foreign_container_and_unknown_fields"]),
    **{("stocktake-schedule-detail", m): E(
        "generic",
        states={"live": ["tests/operations/test_stocktake_discipline.py::test_scheduled_count_skips_missed_intervals_and_dispatch_is_idempotent"]},
        na={"closed_or_archived": "A schedule has no archived state: DELETE removes the row and PATCH edits a live one."},
        roles=_STR_ROLES, tenancy=_STR_TEN) for m in ("PATCH", "DELETE")},
    # ---------------------------------------------------------------- operations: containers, QR batches, reports
    ("containers", "POST"): _creation("Box", ("empty", "holds_items", "linked_to_open_request", "archived"),
                                      roles=[_CONT + "test_each_container_method_has_exact_role_scope_and_denied_write_fence"],
                                      tenancy=[_CONT + "test_all_container_methods_preserve_concealment_and_account_status_before_switch_disclosure"]),
    ("container-detail", "PATCH"): E(
        "Box", states={**_all([_G2 + "test_a_container_field_edit_is_allowed_in_every_state_and_touches_nothing_it_holds"],
                              ("empty", "holds_items", "linked_to_open_request", "archived")),
                       "archived": [_G2 + "test_a_container_field_edit_is_allowed_in_every_state_and_touches_nothing_it_holds",
                                    _G2 + "test_a_container_can_be_archived_and_an_archived_one_restored_without_touching_what_it_holds"],
                       "linked_to_open_request": [_G2 + "test_a_container_field_edit_is_allowed_in_every_state_and_touches_nothing_it_holds",
                                                  _G2 + "test_deactivating_a_box_does_not_block_returning_the_loan_that_holds_it"]},
        seen=["tests/operations/test_container_census_cx9_wp1r3a.py::test_every_container_operation_restores_real_rows_and_exact_audit"],
        roles=[_CONT + "test_each_container_method_has_exact_role_scope_and_denied_write_fence"],
        tenancy=[_CONT + "test_all_container_methods_preserve_concealment_and_account_status_before_switch_disclosure"]),
    ("container-move", "POST"): E(
        "Box", states={"empty": [_CONT + "test_move_refuses_cycles_and_foreign_or_missing_parents_without_changes"],
                       "holds_items": [_CONT + "test_container_kit_move_restores_the_same_parent_and_components"],
                       **_all([_G2 + "test_moving_a_container_in_these_states_re_parents_it_and_changes_nothing_else"],
                              ("linked_to_open_request", "archived"))},
        roles=[_CONT + "test_each_container_method_has_exact_role_scope_and_denied_write_fence"],
        tenancy=[_CONT + "test_move_refuses_cycles_and_foreign_or_missing_parents_without_changes"]),
    ("qr-print-batches", "POST"): _creation("QrPrintBatch", BATCH, roles=[_BATCH_ROLES],
                                            tenancy=[_BATCH_TEN]),
    ("qr-print-batch-items", "POST"): E(
        "QrPrintBatch",
        states={"draft": ["tests/operations/test_qr_batch_freeze.py::test_item_endpoint_emits_audit_only_when_draft_mutation_commits"],
                "printed": ["tests/operations/test_qr_batch_freeze.py::test_non_draft_batch_cannot_add_or_relabel_even_with_a_stale_instance"],
                "archived": [_BATCHES]},
        roles=[_BATCH_ROLES], tenancy=[_BATCH_TEN]),
    ("report-schedules", "POST"): _creation("generic", GEN, roles=[_RS + "test_other_makerspace_manager_and_module_off_are_refused"],
                                            tenancy=[_RS + "test_schedule_needs_a_recipient_and_a_destination_from_the_same_makerspace"]),
    **{("report-schedule-detail", m): E(
        "generic",
        states={"live": [_RS + "test_staff_api_creates_lists_updates_and_deletes_a_schedule"],
                "closed_or_archived": [_RS + "test_archived_reports_disabled_and_creator_without_action_do_not_run"]},
        roles=[_RS + "test_other_makerspace_manager_and_module_off_are_refused"],
        tenancy=[_RS + "test_other_makerspace_manager_and_module_off_are_refused"]) for m in ("PATCH", "DELETE")},
    ("report-schedule-run-now", "POST"): E(
        "generic", states={"live": [_RS + "test_due_schedule_delivers_once_with_a_signed_link_and_advances"],
                           "closed_or_archived": [_RS + "test_archived_reports_disabled_and_creator_without_action_do_not_run"]},
        roles=[_RS + "test_other_makerspace_manager_and_module_off_are_refused"],
        tenancy=[_RS + "test_other_makerspace_manager_and_module_off_are_refused"]),
    ("admin-saved-views", "POST"): _creation("generic", GEN, roles=[_SV + "test_only_managers_share_and_peers_cannot_change_shared_views"],
                                             tenancy=[_SV + "test_private_views_follow_owner_and_refuse_other_tenants"]),
    **{("admin-saved-view-detail", m): E(
        "generic", states={"live": [_SV + "test_updates_preserve_ownership_and_audit_without_copying_private_filters"],
                           "closed_or_archived": [_SV + "test_deleted_view_is_audited_and_list_is_paginated"]},
        roles=[_SV + "test_only_managers_share_and_peers_cannot_change_shared_views"],
        tenancy=[_SV + "test_private_views_follow_owner_and_refuse_other_tenants"]) for m in ("PATCH", "DELETE")},
    ("saved-report-views", "POST"): _creation("generic", GEN, roles=[_SRV + "test_only_manager_may_share_and_report_readers_cannot_open_finance_views"],
                                              tenancy=[_SRV + "test_saved_report_view_tenant_module_and_feature_gates"]),
    **{("saved-report-view-detail", m): E(
        "generic", states={"live": [_SRV + "test_private_report_view_round_trip_reuses_saved_view_and_audits_every_write"],
                           "closed_or_archived": [_SRV + "test_private_report_view_round_trip_reuses_saved_view_and_audits_every_write"]},
        roles=[_SRV + "test_shared_report_view_reauthorizes_reader_and_owner_and_refuses_peer_writes"],
        tenancy=[_SRV + "test_saved_report_view_tenant_module_and_feature_gates"]) for m in ("PATCH", "DELETE")},
    ("admin-makerspace-legal-page", "PUT"): E(
        "generic", states={"live": ["tests/admin_api/test_configuration_routes_cx11b_g4.py::test_legal_page_route_effect_and_fallback_are_exact"],
                           "closed_or_archived": ["tests/operations/test_legal_switch_cx11b_p2.py::test_legal_switch_preserves_space_copy_and_restores_writes"]},
        roles=[_G2I + "test_every_catalogue_role_gets_exactly_its_authority_on_the_space_legal_page",
               _G2I + "test_anonymous_is_refused_on_the_space_legal_page"],
        tenancy=["tests/admin_api/test_configuration_routes_cx11b_g4.py::test_legal_page_route_effect_and_fallback_are_exact"]),
    **{("admin-platform-legal-page", m): E(
        "generic", states={"live": ["tests/admin_api/test_platform_legal_routes_cx11b_g4.py::test_platform_legal_methods_require_platform_authority_and_change_exact_text"]},
        na={"closed_or_archived": "The platform page is one row: PUT replaces it and DELETE restores the built-in text; there is no archived state."},
        roles=["tests/admin_api/test_platform_legal_routes_cx11b_g4.py::test_platform_legal_methods_require_platform_authority_and_change_exact_text"],
        tenancy=["tests/admin_api/test_platform_legal_routes_cx11b_g4.py::test_platform_legal_methods_require_platform_authority_and_change_exact_text"]) for m in ("PUT", "DELETE")},
    # ---------------------------------------------------------------- procurement
    ("to-buy-list", "POST"): _creation("ToBuyItem", TOBUY, roles=[_PROC + "test_hardware_rows_are_visible_and_writable_only_with_a_hardware_action"],
                                       tenancy=["tests/test_procurement.py::test_cross_tenant_items_are_not_visible"]),
    ("to-buy-mark-bought", "POST"): E(
        "ToBuyItem", states=_all(["tests/procurement/test_flow_lend_states.py::test_mark_bought_acts_only_on_an_open_item_and_credits_the_stock_exactly_once"], TOBUY),
        roles=[_PROC + "test_mark_bought_follows_the_stream_authority_and_writes_one_expense"],
        tenancy=[_PROC + "test_another_spaces_manager_and_anonymous_cannot_see_or_move_items"]),
    ("to-buy-detail", "PATCH"): E(
        "ToBuyItem", states={**_all(["tests/procurement/test_flow_lend_states.py::test_a_plain_field_edit_is_allowed_in_every_status_and_never_moves_stock"], TOBUY),
                             "requested": [_PROC + "test_hardware_rows_are_visible_and_writable_only_with_a_hardware_action"],
                             "received": ["tests/procurement/test_flow_lend_states.py::test_a_purchase_moved_to_inventory_cannot_be_reopened_or_cancelled"],
                             "cancelled": ["tests/procurement/test_flow_lend_states.py::test_a_moved_purchase_still_accepts_a_non_status_edit_and_a_received_one_can_still_change_status"]},
        roles=[_PROC + "test_hardware_rows_are_visible_and_writable_only_with_a_hardware_action"],
        tenancy=["tests/test_procurement.py::test_cross_tenant_items_are_not_visible"]),
    ("to-buy-detail", "DELETE"): E(
        "ToBuyItem", states=_all(["tests/procurement/test_flow_lend_states.py::test_delete_is_refused_after_receipt_and_keeps_the_row"], TOBUY),
        roles=["tests/test_procurement.py::test_guest_admin_has_no_procurement_access"],
        tenancy=["tests/test_procurement.py::test_cross_tenant_items_are_not_visible"]),
    ("to-buy-refill-consumable", "POST"): E(
        "ToBuyItem", states=_all(["tests/procurement/test_flow_lend_states.py::test_refill_consumable_acts_only_on_a_received_item"], TOBUY),
        roles=["tests/procurement/test_mod1_refill_http.py::test_refill_is_refused_for_other_tenants_signed_out_and_when_machines_tobuy_is_off"],
        tenancy=["tests/procurement/test_mod1_refill_http.py::test_refill_is_refused_for_other_tenants_signed_out_and_when_machines_tobuy_is_off"]),
    ("to-buy-move-to-printing", "POST"): E("ToBuyItem", states=_all([_G2P + "test_only_a_received_item_moves_into_printing_assets_and_every_other_status_writes_nothing"], TOBUY),
                                           roles=[_G2P + "test_every_catalogue_role_gets_exactly_its_authority_to_move_a_printing_purchase",
                                                  "tests/test_procurement.py::test_print_manager_cannot_edit_hardware_item"],
                                           tenancy=["tests/test_procurement.py::test_cross_tenant_items_are_not_visible"]),
    ("to-buy-receipt-presign", "POST"): E(
        "ToBuyItem", na=_na("Presigns an upload for a receipt; the to-buy item row is not edited.", TOBUY),
        roles=["tests/test_procurement_receipts.py::test_receipt_cross_tenant_and_stream_rbac"],
        tenancy=["tests/test_procurement_receipts.py::test_receipt_cross_tenant_and_stream_rbac"]),
    ("to-buy-receipt-list", "POST"): E(
        "ToBuyItem", na=_na("Attaches a finalized receipt; the item's status is untouched.", TOBUY),
        roles=["tests/test_procurement_receipts.py::test_receipt_cross_tenant_and_stream_rbac"],
        tenancy=["tests/test_procurement_receipts.py::test_receipt_finalize_rejects_foreign_makerspace_key"]),
    ("to-buy-receipt-detail", "DELETE"): E(
        "ToBuyItem", na=_na("Deletes one receipt row; the item's status is untouched.", TOBUY),
        roles=["tests/test_procurement_receipts.py::test_receipt_cross_tenant_and_stream_rbac"],
        tenancy=["tests/test_procurement_receipts.py::test_receipt_cross_tenant_and_stream_rbac"]),
    ("procurement-vendors", "POST"): _creation("generic", GEN, roles=["tests/procurement/test_vendors.py::test_vendors_are_tenant_scoped_and_staff_only"],
                                               tenancy=["tests/procurement/test_vendors.py::test_vendors_are_tenant_scoped_and_staff_only"]),
    ("procurement-vendor-detail", "PATCH"): E(
        "generic", states={"live": ["tests/procurement/test_vendors.py::test_inventory_manager_adds_edits_and_archives_vendors"],
                           "closed_or_archived": ["tests/procurement/test_vendors.py::test_inventory_manager_adds_edits_and_archives_vendors"]},
        roles=["tests/procurement/test_vendors.py::test_vendors_are_tenant_scoped_and_staff_only"],
        tenancy=["tests/procurement/test_vendors.py::test_vendors_are_tenant_scoped_and_staff_only"]),

    # ---------------------------------------------------------------- watch (back-in-stock subscription)
    **{(f"path:{base}/inventory/<pk>/watch/", m): E(
        "InventoryProduct",
        states={"in_stock": ["tests/inventory/test_mod1b_watch_routes.py::test_an_item_already_in_stock_cannot_be_watched"],
                "issued": ["tests/inventory/test_mod1b_watch_routes.py::test_subscribe_and_unsubscribe_each_write_one_row_change_and_one_audit_entry"],
                "archived": ["tests/inventory/test_mod1b_watch_routes.py::test_a_private_or_archived_item_is_a_404_for_subscribe_and_unsubscribe"],
                "hidden_from_public": ["tests/inventory/test_mod1b_watch_routes.py::test_a_private_or_archived_item_is_a_404_for_subscribe_and_unsubscribe"],
                "consumable": ["tests/inventory/test_mod1b_watch_routes.py::test_hidden_availability_mode_refuses_the_watch_without_leaking_a_count"]},
        na={st: "The watch gate reads only publication and availability (nothing available, public, not archived): this state is the same cell as 'issued' or 'in_stock'."
            for st in ("reserved", "partially_returned", "damaged", "lost", "needs_fix", "individual_no_units", "has_open_requests")},
        roles=["tests/inventory/test_public_watch_census_cx9_wp1r3c.py::test_watch_authority_comes_from_membership_for_every_builtin_role_and_is_owner_scoped"],
        tenancy=["tests/inventory/test_mod1b_watch_routes.py::test_the_item_of_another_makerspace_is_a_404_under_this_slug"])
       for base in ("/api/public/<makerspace_slug>", "/api/v1/public/<makerspace_slug>") for m in ("POST", "DELETE")},
    # ---------------------------------------------------------------- /control/ admin actions
    **{("control-action", name): E("AdminAction", states={"allowed_rows": nodes, "refused_rows": nodes})
       for name, nodes in {
           "boxes.qrcode.rebind_selected": ["tests/inventory/test_qr_control_actions_cx9_wp1r3c.py::test_every_registered_qr_action_uses_the_workflow_and_audits_only_a_real_change"],
           "boxes.qrcode.revoke_selected": ["tests/inventory/test_qr_control_actions_cx9_wp1r3c.py::test_every_registered_qr_action_uses_the_workflow_and_audits_only_a_real_change"],
           "operations.qrprintbatch.download_zip_selected": ["tests/operations/test_qr_control_census_cx9_wp1r3c.py::test_every_registered_control_action_obeys_saved_state_and_has_exact_audit_effect"],
           "operations.qrprintbatch.mark_printed_selected": ["tests/operations/test_qr_control_census_cx9_wp1r3c.py::test_every_registered_control_action_obeys_saved_state_and_has_exact_audit_effect"],
       }.items()},
    **{("control-action", name): E("AdminAction", states={
        "allowed_rows": ["tests/test_operations_admin_actions.py::test_stocktake_admin_complete_and_approve_actions_transition_status"],
        "refused_rows": ["tests/operations/test_stocktake_admin_refusals_r1.py::test_invalid_admin_bulk_action_redirects_with_one_error_and_no_mutation"]})
       for name in ("operations.stocktakesession.complete_selected", "operations.stocktakesession.approve_selected",
                    "operations.stocktakesession.apply_adjustments_selected")},
    **{("control-action", "inventory.inventoryproduct." + n): E("AdminAction", states={
        "allowed_rows": ["tests/test_admin_parity_actions.py::test_needs_fix_repair_and_scrap_actions_mirror_api_transaction_and_audit"],
        "refused_rows": ["tests/test_admin_parity_actions.py::test_needs_fix_overdraw_is_rejected_without_side_effects"]})
       for n in ("repair_needs_fix", "scrap_needs_fix")},
    ("control-action", "inventory.inventoryproduct.generate_qr_assets"): E("AdminAction", states={
        "allowed_rows": ["tests/test_operations_admin_actions.py::test_generate_qr_assets_admin_action_creates_assets_and_qr_codes"],
        "refused_rows": [_IS + "test_unit_generation_creates_units_only_for_an_individual_item_and_never_touches_a_quantity_item"]}),
    ("control-action", "inventory.inventoryproduct.adjust_quantities"): E("AdminAction", states={
        "allowed_rows": ["tests/inventory/test_inventory_fields_cx9_wp1r3a.py::test_every_quantity_adjustment_delta_combination_has_exact_buckets_receipt_and_audit"],
        "refused_rows": [_IS + "test_quantity_adjustment_never_moves_held_buckets_and_never_goes_negative_in_any_state"]}),
    ("control-action", "hardware_requests.hardwarerequest.set_return_due"): E("AdminAction", states={
        "allowed_rows": [_CEN], "refused_rows": [_CEN]}),
    ("control-action", "hardware_requests.hardwarerequest.assign_box_selected"): E("AdminAction", states={
        "allowed_rows": [_CEN], "refused_rows": [_CEN]}),
    # Django admin views registered as routes (not row actions).
    ("hardware_requests_hardwarerequest_review", "*"): E(
        "HardwareRequest",
        states={"pending_approval": ["tests/test_hardware_admin_actions.py::test_the_review_page_accepts_one_request",
                                     "tests/test_hardware_admin_actions.py::test_the_review_page_refuses_to_reject_without_a_reason"]},
        na={**{st: "The /control/ review page decides only a pending request, through the workflow module; every other status is refused by the same workflow guard (test_state_census)."
               for st in HR if st != "pending_approval"},
            "tenancy": "A superadmin-only /control/ page: the platform operator is not tenant-scoped."},
        roles=["tests/test_hardware_admin_actions.py::test_the_review_page_is_closed_to_a_non_superadmin"]),
    ("inventory_inventoryproduct_bulk_import", "*"): E(
        "InventoryProduct", states=_all([_IS + "test_a_re_import_updates_descriptive_fields_but_never_the_stock_buckets_in_any_state"], PROD),
        na={"roles": "A superadmin-only /control/ page.", "tenancy": "A superadmin-only /control/ page: the platform operator is not tenant-scoped."}),
    ("operations_stocktakesession_count", "*"): E(
        "StocktakeSession", states=_all([_ST], SESSION),
        na={"roles": "A superadmin-only /control/ page.", "tenancy": "A superadmin-only /control/ page: the platform operator is not tenant-scoped."}),
    ("operations_stocktransfer_add", "*"): E(
        "InventoryAsset", states={s: [_T + "test_every_serialized_asset_status_pair_uses_availability_buckets"] for s in ASSET},
        na={"roles": "A superadmin-only /control/ page.", "tenancy": "A superadmin-only /control/ page: the platform operator is not tenant-scoped."}),
    ("control-storage", "*"): E(
        "generic", na={"live": "Platform storage console: it reads and queues storage jobs and moves no lending state.",
                       "closed_or_archived": "Platform storage console: no archived object.",
                       "roles": "Platform authority only.", "tenancy": "Platform authority only: not tenant-scoped."}),
    # ---------------------------------------------------------------- management commands
    **{("command", name): E("Command", na={
        "run": "Managed-cloud / platform maintenance command: it moves no lending quantity or request status (the cloud runtime suites own its proof).",
        "rerun_idempotent": "Managed-cloud / platform maintenance command: it moves no lending quantity or request status (the cloud runtime suites own its proof)."})
       for name in ("backfill_report_rollups", "bind_legacy_storage_receipts", "cancel_cloud_delivery", "migrate_cloud_storage",
                    "openapi_contract_check", "reconcile_cloud_email", "reconcile_cloud_outbox", "reconcile_cloud_storage",
                    "resume_cloud_storage", "verify_storage")},
    ("command", "run_scheduled_tasks"): E("Command", states={
        "run": ["tests/test_scheduled_tasks.py::test_due_only_runs_a_task_whose_interval_has_elapsed"],
        "rerun_idempotent": ["tests/test_scheduled_tasks.py::test_due_only_skips_a_task_that_just_ran"]}),
    ("command", "send_return_reminders"): E("Command", states={
        "run": ["tests/test_return_reminders.py::test_send_return_reminders_emails_only_overdue_active_unreminded_requests"],
        "rerun_idempotent": ["tests/test_return_reminders.py::test_run_return_reminders_does_not_send_when_request_already_claimed"]}),
    **{("command", name): E("Command", states={"run": [node]},
                            na={"rerun_idempotent": "Development-only data seeder: it refuses outside development, so a re-run is a developer reset, not a production edit."})
       for name, node in {
           "seed_demo": "tests/test_seed_demo.py::test_seed_demo_creates_three_spaces_staff_and_inventory",
           "seed_e2e": "tests/test_seed_e2e.py::test_seed_e2e_creates_a_fresh_makerspace_with_both_requests",
           "seed_showcase": "tests/operations/test_seed_showcase.py::test_seed_showcase_builds_every_state_and_rebuilds_with_reset"}.items()},
}

# Reviewed N/A for surfaces that have no role-family or foreign-id dimension of their own (promoted from open, 1139).
_CTRL = "A /control/ admin action: superadmin-only (platform authority), so there is no staff role family; rows are chosen from the admin changelist, not by a tenant-scoped id."
_CTRL_TEN = "A /control/ admin action runs as the platform operator, who is not tenant-scoped; per-row tenancy is carried by the service it calls (see the cited state tests)."
_CMD = "A management command run by the operator or the scheduler: no request actor, so no role family."
_CMD_TEN = "A management command acts on every space by design and takes no tenant id."
for _k, _e in EDIT_FLOW_MATRIX.items():
    if _k[0] == "control-action":
        _e["na"].setdefault("roles", _CTRL)
        _e["na"].setdefault("tenancy", _CTRL_TEN)
    elif _k[0] == "command":
        _e["na"].setdefault("roles", _CMD)
        _e["na"].setdefault("tenancy", _CMD_TEN)
