"""D13 area edges, ledger cells WP1 and WP2 (CX9-RECONCILIATION.md, C3 "open").

Each cell names the functional edges the ledger listed. Every edge carries at least one proof:
  ``path::function`` - an existing test (the census asserts it exists; frontend: ``path::<it title>``),
  ``LINK:app>upstream`` - structural link plus generic independence checks; NOT actual-reader proof,
  ``NOLINK:app>module`` - structural independence: the census asserts the source holds NO switch read of
                          that module in that app, and refuses unresolved dynamic readers; NOT behaviour proof,
  ``NA: reason`` - the edge cannot exist (reason written out).
"""
OFFSTATE_IDENTITY = "tests/modules/test_offstate_identity.py::"
LOAN_FLOW = "tests/modules/test_flow_audit_loan_lifecycle.py::"
WRITE_GUARD = "tests/r2_superadmin_local/test_read_only_mode.py::test_writes_are_refused_for_staff"
DIRECT_WRITE = ("tests/census/test_connections_census_D13_write_routes.py::"
                "test_actual_writer_refuses_before_rows_and_restores_after_the_gate_opens")
SPINE_NOTIFY = ("tests/modules/test_offstate_notifications.py::"
                "test_all_notification_modules_off_leave_submit_issue_and_return_working")
CHARGES_OFF = ("tests/hardware_requests/test_mod1b_loan_money_rail.py::"
               "test_charges_off_records_no_loan_money_and_never_blocks_the_handover")
KIT = ("tests/hardware_requests/test_loan_policy_switches_cx11b_p1.py::"
       "test_kit_checklist_policy_hides_and_restores_the_same_required_components")
QR_CONSUMERS = ("tests/inventory/test_qr_census_cx9_wp1r3c.py::"
                "test_each_qr_operation_survives_optional_consumer_removal_and_restore")
COLLECTION = ("tests/hardware_requests/test_collection_census_cx9_wp1r3b.py::"
              "test_collection_restores_own_modules_and_is_independent_of_loan_switches")

CELLS_A = {
    3: ("asset_units", {
        "parent product archive/plan joins": (
            "tests/inventory/test_asset_restore_races_cx7_p4a.py::"
            "test_restore_asset_max_next_retains_archived_parent_and_all_children",
            "tests/test_mod1b_qr_eligibility.py::"
            "test_an_asset_qr_needs_an_available_unit_and_an_unarchived_stocked_product"),
        "container/QR consumers": (QR_CONSUMERS, "LINK:boxes>asset_units", "LINK:operations>asset_units"),
        "procurement unit creation": (
            "tests/procurement/test_stock_routes_cx11b_g2.py::test_stock_handoff_changes_the_exact_subject_after_restore",
            "NOLINK:procurement>asset_units"),
        "print-batch consumer (R12)": (
            "tests/inventory/test_cross_audit_asset_creators_cx9_wp1.py::"
            "test_unit_generation_cannot_write_print_batch_while_that_module_is_off",
            "tests/operations/test_cross_audit_qr_batches_cx9_wp1.py::"
            "test_existing_label_zip_is_independent_of_optional_consumers"),
        "own switch off/restored": (
            "tests/inventory/test_asset_routes_cx9_wp1r3a.py::"
            "test_every_unit_route_honors_asset_units_off_then_restores_the_same_unit", "LINK:admin_api>asset_units"),
    }),
    9: ("bulk_import", {
        "source freeze": ("tests/inventory/test_import_workers_cx9_wp1r3d.py::"
                          "test_bounded_worker_frozen_source_keeps_job_and_physical_stock", WRITE_GUARD, DIRECT_WRITE),
        "accounts/membership/public_inventory": (
            "tests/inventory/test_import_census_cx9_wp1r3d.py::"
            "test_every_import_operation_optional_account_and_public_consumers", "LINK:inventory>bulk_import"),
        "pack configuration": ("tests/admin_api/test_pack_census_cx9_wp1r3d.py::"
                               "test_every_tenant_pack_semantic_off_restores_configuration_and_physical_history",
                               "LINK:makerspaces>feature:packs.import"),
        "retained box/QR": ("tests/test_external_qr_import.py::test_bulk_import_module_off_refuses_the_qr_column_route",
                            "tests/test_external_qr_import.py::test_import_links_existing_labels_atomically_with_their_rows"),
        "personal-token connections": (
            "tests/census/test_connections_census_D13_import_routes.py::"
            "test_import_route_token_on_off_and_restore_keeps_the_same_product",
            "tests/apiclients/test_cross_audit_mixed_creators_cx9_wp4.py::"
            "test_each_creator_zero_then_restored_uses_the_same_pending_identity", "NOLINK:apiclients>bulk_import"),
    }),
    15: ("containers", {
        "scanner consumer": ("tests/modules/test_combo_handover_pins.py::"
                             "test_direct_handout_box_scan_still_sets_container_with_containers_off", QR_CONSUMERS,
                             "LINK:boxes>containers"),
        "asset_units consumer": ("tests/inventory/test_asset_links_cx9_wp1r3a.py::"
                                 "test_unit_box_body_substitution_never_accepts_a_foreign_container",
                                 "LINK:operations>asset_units"),
        "loan issue/return kit-evidence": (KIT, "LINK:hardware_requests>containers",
                                           "tests/test_kit_checklists.py::test_outstanding_kit_stays_checkable_after_feature_disabled"),
    }),
    20: ("evidence_uploads", {
        "backup/export/tenant-import staging reads": (
            "tests/backup/test_cross_audit_capture_restore_cx9_wp6.py::"
            "test_staged_capture_restores_final_key_without_changing_source_bytes",
            "tests/tenant_migration/test_tenant_dump_policy_d2.py::test_objects_are_packaged_from_immutable_staging_with_sha256",
            "tests/tenant_migration/test_gf4_event_asset_publication.py::"
            "test_import_key_allocator_reserves_receipt_final_and_staging_names_even_if_both_absent"),
        "source freeze/read-only": ("tests/evidence/test_reservation_cleanup_leases_cx7_r1.py::"
                                    "test_sweep_uses_retention_admission_and_keeps_suspension_and_source_fences",
                                    WRITE_GUARD, DIRECT_WRITE),
        "same-key lease": ("tests/evidence/test_reservation_cleanup_leases_cx7_r1.py::"
                           "test_expired_promotion_is_fenced_even_if_the_old_worker_completes_late",
                           "tests/evidence/test_reservation_cleanup_leases_cx7_r1.py::"
                           "test_fresh_promotion_keeps_all_debt_and_never_deletes"),
        "consumer domains off/on": (
            "tests/evidence/test_upload_transport_quotas_cx7_p4a.py::"
            "test_evidence_upload_module_off_preserves_rows_on_restores_same_payload",
            "NOLINK:evidence>machine_service", "NOLINK:evidence>events", "NOLINK:evidence>machines"),
    }),
    26: ("guest_handover", {
        "machine_service collection vs lending": (COLLECTION, "LINK:operations>guest_handover"),
        "member/contact/presence": (
            OFFSTATE_IDENTITY + "test_guest_handover_off_keeps_the_action_scoped_staff_handout_path",
            "tests/hardware_requests/test_checkout_switches_cx11b_p1.py::"
            "test_contact_checkout_policy_off_refuses_taking_but_preserves_returns_and_restores",
            "LINK:inventory>presence", "LINK:hardware_requests>member_accounts"),
        "pay-before-pickup": ("tests/hardware_requests/test_loan_payments.py::"
                              "test_blocking_deposit_refuses_issue_before_evidence_is_checked", CHARGES_OFF,
                              "tests/machines/test_switch_worker_policy_cx11b.py::"
                              "test_pay_before_pickup_off_allows_handover_on_requires_settlement_without_erasing_debt"),
        "notification links": (SPINE_NOTIFY,),
        "own surface off/on": (OFFSTATE_IDENTITY + "test_guest_handover_off_refuses_its_own_url_surface_and_on_restores_it",
                               OFFSTATE_IDENTITY + "test_guest_handover_off_leaves_the_admin_reviewed_request_queues_working"),
    }),
    33: ("inventory", {
        "procurement join": ("tests/procurement/test_stock_routes_cx11b_g2.py::"
                             "test_stock_handoff_changes_the_exact_subject_after_restore",),
        "machines join": ("tests/census/test_connections_census_D13_citation_edges.py::"
                          "test_machine_consumables_keep_the_exact_seeded_row_across_inventory_master_off",
                          "tests/modules/test_inventory_switch_off_254.py::test_machine_consumables_keep_working_with_inventory_off",
                          "LINK:inventory>machines", "LINK:inventory>machine_service"),
        "bookings join": ("tests/scope_hardening/test_batch4_0120.py::"
                          "test_consumable_sources_drop_event_and_booking_plans_when_modules_are_off",
                          "LINK:inventory>bookings", "LINK:hardware_requests>bookings"),
        "loans join": ("tests/modules/test_family_inventory_only.py::"
                       "test_inventory_only_default_on_account_borrow_and_off_preserves_data",
                       "LINK:inventory>feature:loans.enabled"),
        "charges join": ("tests/hardware_requests/test_charge_census_cx9_wp1r3b.py::"
                         "test_master_and_domain_off_leave_no_registered_loan_charge_or_checkout",),
        "plan join": ("tests/inventory/test_availability_limits_window_mutation_pins_0120.py::"
                      "test_a_plan_overrides_each_cap_only_when_it_sets_one", "LINK:inventory>membership"),
        "public-watch notifications": (
            "tests/inventory/test_public_kit_watch_routes_cx11b_g4.py::"
            "test_watch_route_changes_only_the_callers_watch_and_retains_it_off",
            "tests/inventory/test_public_watch_census_cx9_wp1r3c.py::"
            "test_watch_independence_of_member_account_and_event_modules_does_not_grant_membership",
            "LINK:integrations>feature:inventory.notify_when_back"),
    }),
    40: ("lending", {
        "event/booking cancellation": (
            LOAN_FLOW + "test_cancelling_the_event_and_the_booking_after_issue_leaves_the_loan_issued_and_returnable",
            LOAN_FLOW + "test_switching_events_and_bookings_off_and_on_replays_nothing_and_keeps_the_loan_and_links"),
        "machines/kit": (KIT, COLLECTION),
        "member accounts/membership/presence": (
            "tests/modules/test_combo_lapsed_borrowing.py::"
            "test_self_checkout_with_membership_uninstalled_still_needs_a_member_but_not_a_term",
            "tests/test_m4_member_borrowing.py::test_current_waiver_is_required_before_member_request_mutates_and_check_in_is_not",
            OFFSTATE_IDENTITY + "test_each_identity_module_off_leaves_the_complete_loan_spine_working",
            "LINK:inventory>presence", "LINK:hardware_requests>membership"),
        "charges": (LOAN_FLOW + "test_a_damaged_event_linked_loan_raises_one_loan_charge_without_any_payment_rail",
                    CHARGES_OFF),
        "email": ("tests/modules/test_flow_audit_email_by_module.py::"
                  "test_email_off_records_a_skip_and_sends_nothing_without_raising",),
        "existing issued returns": (
            "tests/modules/test_combo_lapsed_borrowing.py::test_a_member_who_lapses_mid_loan_can_still_return_the_tool",
            "tests/hardware_requests/test_loan_switches_cx11b_p1.py::"
            "test_renewal_switch_keeps_issued_loan_and_restores_due_extension"),
    }),
    64: ("request_workflow", {
        "events at submit": ("tests/hardware_requests/test_submit_routes_cx11b_g4.py::"
                             "test_request_creation_has_a_real_pending_row_items_and_receipt", "LINK:hardware_requests>events"),
        "bookings at submit/issue/return": (LOAN_FLOW + "test_switching_events_and_bookings_off_and_on_replays_nothing_and_keeps_the_loan_and_links",
                                            "LINK:hardware_requests>bookings"),
        "presence at submit": ("tests/test_m4_member_borrowing.py::"
                               "test_current_waiver_is_required_before_member_request_mutates_and_check_in_is_not",
                               "LINK:inventory>presence"),
        "member_accounts at submit": ("tests/test_request_submit_requires_account.py::"
                                      "test_a_signed_in_caller_also_uses_the_contact_path_without_member_accounts",
                                      "LINK:hardware_requests>member_accounts"),
        "membership at submit": ("tests/test_request_membership_module_b1.py::"
                                 "test_membership_off_allows_an_authenticated_non_member_to_submit_request",
                                 "tests/test_request_membership_module_b1.py::"
                                 "test_membership_on_still_refuses_an_authenticated_non_member"),
        "charges at issue/return": (CHARGES_OFF, "tests/modules/test_flow_audit_money_more_domains.py::"
                                    "test_a_loan_late_fee_with_the_rail_uninstalled_runs_the_whole_offline_lifecycle"),
        "notifications at submit/issue/return": (SPINE_NOTIFY,),
    }),
    76: ("staff_admin", {
        "membership/member_accounts off": ("tests/admin_api/test_core_routes_cx11a_a1.py::"
                                           "test_core_admin_route_keeps_authorized_effect_on_off_and_restored",
                                           "LINK:admin_api>membership"),
        "public modules off": ("tests/admin_api/test_cross_audit_console_cx9_wp1.py::"
                               "test_console_product_creator_restores_exact_stock_after_each_surface_gate",
                               "LINK:admin_api>public_inventory"),
        "payments rail off keeps handover/settlement": (
            "tests/modules/test_offstate_money.py::test_payments_off_still_lets_staff_record_offline_money",
            "tests/modules/test_offstate_money.py::test_payments_off_still_lets_the_webhook_settle_an_existing_charge",
            "LINK:admin_api>payments"),
    }),
    83: ("stock_transfers", {
        "both-endpoint availability": ("tests/operations/test_transfer_census_cx9_wp1r3d.py::"
                                       "test_cross_space_creator_requires_destination_switch_before_stock_or_audit",),
        "assets/containers/QR consumers": ("tests/operations/test_transfer_routes_cx11b_g4.py::"
                                           "test_transfer_route_retains_subject_and_moves_the_selected_asset",
                                           "LINK:operations>asset_units", "LINK:operations>qr_management"),
        "loan consumers": ("tests/inventory/test_availability_holds_mutation_pins_0120.py::"
                           "test_a_transfer_is_refused_when_only_reserved_stock_covers_it",
                           "LINK:operations>feature:loans.enabled"),
        "independent endpoint visibility": (
            "tests/backup/test_tenant_projection.py::test_owned_cross_space_transfer_keeps_row_but_nulls_foreign_side",
            "tests/backup/test_tenant_projection.py::test_inbound_transfer_is_snapshot_only_and_its_lines_are_excluded"),
    }),
    89: ("stocktake", {
        "manual/scheduled/control creators": (
            "tests/operations/test_stocktake_creator_interconnections_cx7_p4a.py::"
            "test_stocktake_module_off_retains_same_creator_payload_then_on_admits_it",
            "tests/operations/test_stocktake_creator_interconnections_cx7_p4a.py::"
            "test_scheduled_creator_off_has_no_intent_or_session_on_restores_retained_schedule"),
        "inventory/assets/containers": ("tests/operations/test_stocktake_routes_cx11b_g4.py::"
                                        "test_stocktake_workflow_route_effect_and_retention",
                                        "LINK:operations>asset_units", "LINK:operations>feature:loans.enabled"),
        "device shelf policy and reports": ("tests/devices/test_shelf_report_cx9_wp2r3b.py::"
                                            "test_stocktake_report_switch_and_producer_switch_have_independent_retained_history",
                                            "LINK:operations>devices"),
        "frozen/paused source": (DIRECT_WRITE, WRITE_GUARD, "tests/r2_superadmin_local/test_read_only_mode.py::test_lift_restores_writes"),
    }),
}
