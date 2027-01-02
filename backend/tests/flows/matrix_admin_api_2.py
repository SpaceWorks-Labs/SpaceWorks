"""Edit-flow registry for the `admin_api` module (part 2/3) (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-machine-operators", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_authority_notice_writers.py::test_direct_machine_operator_admin_loss_is_mandatory_and_gain_optional", "tests/machines/test_authority_notice_writers.py::test_operator_http_reauth_foreign_role_module_and_success_boundaries", "tests/machines/test_authority_notice_writers.py::test_simultaneous_operator_removal_has_one_loss_receipt"], "closed_or_archived": ["tests/machines/test_flow_audit_mach_1136.py::test_every_machine_writer_refuses_a_retired_machine_with_machine_retired", "tests/test_machines.py::test_remove_operator_rejected_on_retired_machine"]},
        roles=["tests/machines/test_authority_notice_writers.py::test_operator_http_reauth_foreign_role_module_and_success_boundaries", "tests/test_machines.py::test_full_operator_can_delegate_non_full_and_retire_but_cannot_grant_full", "tests/test_machines.py::test_machine_types_custom_create_scope_permissions_and_global_uniqueness"],
        tenancy=["tests/machines/test_authority_notice_writers.py::test_operator_http_reauth_foreign_role_module_and_success_boundaries"],
    ),
    ("admin-machine-publicity", "PATCH"): E(
        "generic",
        states={"live": ["tests/test_machines.py::test_full_operator_cannot_publish_and_normal_patch_cannot_change_publicity", "tests/test_machines.py::test_publicity_scope_permission_and_module_checks_are_ordered", "tests/test_machines.py::test_publicity_toggle_requires_manage_machines_and_returns_public_preview", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/test_machines.py::test_full_operator_cannot_publish_and_normal_patch_cannot_change_publicity", "tests/test_machines.py::test_publicity_scope_permission_and_module_checks_are_ordered"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-file-detail", "DELETE"): E(
        "generic",
        states={"live": ["tests/organizations/test_org_machine_service_reach.py::test_org_direct_collection_is_completed_only_and_cannot_mutate_lifecycle"]},
        roles=["tests/organizations/test_org_machine_service_reach.py::test_org_direct_collection_is_completed_only_and_cannot_mutate_lifecycle"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-file-finalize", "POST"): E(
        "generic",
        states={"live": ["tests/organizations/test_org_machine_service_reach.py::test_org_direct_collection_is_completed_only_and_cannot_mutate_lifecycle"]},
        roles=["tests/organizations/test_org_machine_service_reach.py::test_org_direct_collection_is_completed_only_and_cannot_mutate_lifecycle"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-file-presign", "POST"): E(
        "generic",
        states={"live": ["tests/organizations/test_org_machine_service_reach.py::test_org_direct_collection_is_completed_only_and_cannot_mutate_lifecycle"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/organizations/test_org_machine_service_reach.py::test_org_direct_collection_is_completed_only_and_cannot_mutate_lifecycle"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-payment-mark-offline", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_machine_scope_surfaces.py::test_a_machine_payment_is_404_for_the_other_team", "tests/payments/test_connect.py::test_connect_payment_keeps_snapshot_after_provider_switch_to_raw"], "closed_or_archived": ["tests/payments/test_connect.py::test_raw_payment_fails_closed_after_provider_switch_to_connect"]},
        tenancy=["tests/machines/test_machine_scope_surfaces.py::test_a_machine_payment_is_404_for_the_other_team"],
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-payment-mark-offline-POST]"],
    ),
    ("admin-machine-service-payment-waive", "POST"): E(
        "generic",
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-payment-waive-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_member_gm2x.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_the_remaining_machine_staff_routes"],
    ),
    ("admin-machine-service-printer-pool-adjustments", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-printer-pool-adjustments-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-printer-pool-detail", "PATCH"): E(
        "generic",
        states={"live": ["tests/machines/test_consumable_type_scope_api.py::test_visibility_patch_updates_the_pool_and_records_an_audit_event"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-printer-pool-detail-PATCH]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-printer-pools", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_machine_scope_authorization.py::test_pool_creation_rejects_an_out_of_scope_bound_machine", "tests/machines/test_machine_scope_authorization.py::test_shared_pool_creation_remains_allowed_for_scoped_manager"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-printer-pools-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-printer-typed-manual-usage", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_machine_scope_authorization.py::test_manual_usage_submission_rejects_an_out_of_scope_machine", "tests/machines/test_machine_scope_authorization.py::test_manual_usage_submission_rejects_out_of_scope_service_request"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-printer-typed-manual-usage-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-request-accept", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-request-accept-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-request-cancel", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/census/test_service_cancel_census_D02.py::test_staff_cancel_retry_answers_the_cancelled_request_without_writing", "tests/census/test_service_cancel_census_D02.py::test_staff_cancel_with_another_reason_keeps_the_first_cancellation", "tests/machines/test_service_cancel_api.py::test_staff_cancel_route_uses_manage_scope_and_returns_null_eta", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-request-cancel-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-request-collect", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_collect_at_desk.py::test_desk_collect_switch_off", "tests/events/test_collect_at_desk.py::test_desk_records_a_cash_receipt", "tests/events/test_collect_at_desk.py::test_desk_terminal_rail_conflict_is_a_typed_409", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/test_r1_authz_races.py::test_collect_refuses_when_membership_is_revoked_after_lookup", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/fixed_roles/test_event_booking_handover_roles.py::test_handover_collects_only_completed_machine_jobs"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-request-complete", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_quote_switch_money_cx5.py::test_completion_without_online_rail_records_one_unclaimed_charge_capped_at_the_quote", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-request-complete-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-request-fail", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-request-fail-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-request-list-create", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_machine_scope_authorization.py::test_staff_service_submission_rejects_an_out_of_scope_machine", "tests/stage4/test_s4b_member_pickers.py::test_machine_intake_refuses_nonmember_ids_before_workflow", "tests/test_p4_membership_revocation.py::test_ineligible_member_is_not_accepted_as_service_requester"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-request-list-create-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-request-reject", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-request-reject-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-request-reprint", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_reprint_quota_creators_cx7.py::test_reprint_http_max_then_max_plus_one_has_exact_error_and_no_child", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-request-reprint-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-service-request-start", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_machine_scope_authorization.py::test_explicit_start_rejects_out_of_scope_machine_without_state_changes", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-service-request-start-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-session-amend", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_machine_sessions_api.py::test_staff_start_stop_list_and_review_flow"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-session-amend-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-session-assign", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_machine_sessions_api.py::test_unattributed_device_session_is_assigned_then_confirmed"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-session-assign-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-session-confirm", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_machine_sessions_api.py::test_staff_start_stop_list_and_review_flow", "tests/machines/test_machine_sessions_api.py::test_unattributed_device_session_is_assigned_then_confirmed", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-session-confirm-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-session-stop", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_machine_sessions_api.py::test_a_machine_manager_of_another_type_cannot_act", "tests/machines/test_machine_sessions_api.py::test_switch_off_hides_every_route_and_keeps_the_data_and_manual_usage", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/machines/test_machine_sessions_api.py::test_a_machine_manager_of_another_type_cannot_act"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-sessions", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_machine_sessions_api.py::test_staff_start_stop_list_and_review_flow"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-sessions-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-set-status", "POST"): E(
        "generic",
        states={"live": ["tests/test_machines.py::test_operator_access_levels_bound_operate_and_manage_actions", "tests/test_machines.py::test_set_status_validates_status_and_writes_audit_log", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/test_machines.py::test_retired_machine_is_offline_rejects_mutations_and_has_no_delete_route", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-set-status-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-type-detail", "PATCH"): E(
        "generic",
        states={"live": ["tests/test_machines.py::test_builtin_machine_type_rename_is_rejected", "tests/test_machines.py::test_custom_machine_type_can_be_renamed_without_changing_server_fields", "tests/test_machines.py::test_machine_type_rename_is_404_across_tenants"]},
        na={"closed_or_archived": "a machine type has no closed state (the model has no status, is_active or archived field; retiring is by delete, refused while machines use it), so only the live state exists"},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-type-detail-PATCH]"],
        tenancy=["tests/test_machines.py::test_machine_type_rename_is_404_across_tenants"],
    ),
    ("admin-machine-type-email-template-detail", "PATCH"): E(
        "generic",
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-type-email-template-detail-PATCH]"],
        tenancy=["tests/flows/test_sweep_tenancy_member_gm2x.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_the_remaining_machine_staff_routes"],
    ),
    ("admin-machine-type-email-template-reset", "POST"): E(
        "generic",
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-type-email-template-reset-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_member_gm2x.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_the_remaining_machine_staff_routes"],
    ),
    ("admin-machine-type-job-settings", "PUT"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        na={"closed_or_archived": "a machine type has no closed state (the model has no status, is_active or archived field; retiring is by delete, refused while machines use it), so only the live state exists"},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-type-job-settings-PUT]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-type-policy", "PUT"): E(
        "generic",
        states={"live": ["tests/machines/test_certification_ui_api.py::test_policy_is_tenant_local_and_requires_space_manager_identity"]},
        na={"closed_or_archived": "a machine type has no closed state (the model has no status, is_active or archived field; retiring is by delete, refused while machines use it), so only the live state exists"},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-type-policy-PUT]"],
        tenancy=["tests/machines/test_certification_ui_api.py::test_policy_is_tenant_local_and_requires_space_manager_identity"],
    ),
    ("admin-machine-type-pricing-detail", "PUT"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        na={"closed_or_archived": "a machine type has no closed state (the model has no status, is_active or archived field; retiring is by delete, refused while machines use it), so only the live state exists"},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-type-pricing-detail-PUT]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-type-session-settings", "PUT"): E(
        "generic",
        states={"live": ["tests/machines/test_machine_sessions_api.py::test_session_settings_per_type_through_the_settings_layer"]},
        na={"closed_or_archived": "a machine type has no closed state (the model has no status, is_active or archived field; retiring is by delete, refused while machines use it), so only the live state exists"},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-type-session-settings-PUT]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-types", "POST"): E(
        "generic",
        states={"live": ["tests/test_machines.py::test_duplicate_custom_type_slug_returns_400_not_500", "tests/test_machines.py::test_machine_types_custom_create_scope_permissions_and_global_uniqueness"]},
        na={"closed_or_archived": "collection create: there is no existing machine type whose closed state could refuse it; a create under a closed tenant is the tenant/module gate, not an edit state of this object"},
        roles=["tests/test_machines.py::test_machine_types_custom_create_scope_permissions_and_global_uniqueness"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-unretire", "POST"): E(
        "generic",
        states={"live": ["tests/test_machines.py::test_only_machine_admin_or_type_manager_can_unretire", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-unretire-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-usage", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_machine_sessions_api.py::test_switch_off_hides_every_route_and_keeps_the_data_and_manual_usage", "tests/test_machines.py::test_operator_access_levels_bound_operate_and_manage_actions"], "closed_or_archived": ["tests/test_machines.py::test_retired_machine_is_offline_rejects_mutations_and_has_no_delete_route", "tests/test_machines.py::test_usage_ledger_lists_entries_sums_detail_and_rejects_invalid_or_retired"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-usage-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machines", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_creator_limit_concurrency_cx7.py::test_two_machine_http_creates_at_last_slot_have_one_exact_refusal", "tests/machines/test_creator_limits_cx7.py::test_machine_last_slot_and_next_refusal_keep_existing_rows", "tests/machines/test_public_machine_detail.py::test_disclosures_are_persisted_on_create_and_invalid_fields_are_refused"]},
        na={"closed_or_archived": "collection create: there is no existing machine whose closed state could refuse it; a create under a closed tenant is the tenant/module gate, not an edit state of this object"},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machines-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-makerspace", "PATCH"): E(
        "generic",
        states={"live": ["tests/backup/test_tenant_projection.py::test_cross_tenant_fields_are_nulled_and_preserved_as_provenance", "tests/backup/test_tenant_projection.py::test_event_collaboration_is_snapshot_only_in_both_directions", "tests/backup/test_tenant_projection.py::test_event_registration_policy_is_preserved_in_backup_projection"], "closed_or_archived": ["tests/backup/test_tenant_projection.py::test_transfer_owner_source_disagreement_fails_archive_projection", "tests/makerspaces/test_archive_requests.py::test_the_access_toggle_is_no_longer_writable"]},
        roles=["tests/census/test_connections_census_D13_declared.py::test_capability_link_both_directions", "tests/makerspaces/test_public_stats_holder_names.py::test_space_manager_can_patch_holder_names_but_inventory_manager_cannot", "tests/makerspaces/test_theme_contrast.py::test_inventory_manager_cannot_update_a_theme"],
        tenancy=["tests/backup/test_tenant_projection.py::test_cross_tenant_fields_are_nulled_and_preserved_as_provenance", "tests/backup/test_tenant_projection.py::test_event_collaboration_is_snapshot_only_in_both_directions", "tests/backup/test_tenant_projection.py::test_event_registration_policy_is_preserved_in_backup_projection"],
    ),
    ("admin-makerspace-archive-request-withdraw", "POST"): E(
        "generic",
    ),
    ("admin-makerspace-archive-requests", "POST"): E(
        "generic",
    ),
    ("admin-makerspace-cover", "DELETE"): E(
        "generic",
    ),
    ("admin-makerspace-cover", "POST"): E(
        "generic",
    ),
    ("admin-makerspace-cover", "PUT"): E(
        "generic",
    ),
    ("admin-makerspace-domain-settings", "PATCH"): E(
        "generic",
    ),
    ("admin-makerspace-email-test", "POST"): E(
        "generic",
        states={"live": ["tests/parity_0120/e_b8/test_smtp_gate.py::test_failed_probe_keeps_smtp_inactive_and_success_activates_until_edited", "tests/parity_0120/e_b8/test_smtp_gate.py::test_probe_needs_manage_makerspace_and_a_configured_account"]},
    ),
    ("admin-makerspace-logo", "DELETE"): E(
        "generic",
    ),
    ("admin-makerspace-logo", "POST"): E(
        "generic",
    ),
    ("admin-makerspace-logo", "PUT"): E(
        "generic",
    ),
    ("admin-makerspace-payment-connect-onboard", "POST"): E(
        "generic",
        states={"live": ["tests/payments/test_connect.py::test_connect_callback_consumes_state_stores_account_and_rejects_replay", "tests/payments/test_connect.py::test_connect_callback_replacement_revokes_previous_account", "tests/payments/test_connect.py::test_connect_onboarding_uses_fixed_redirect_and_stores_only_hashed_state"], "closed_or_archived": ["tests/payments/test_connect_corrective.py::test_callback_rejects_actor_after_membership_is_revoked"]},
        roles=["tests/payments/test_connect.py::test_older_oauth_callback_cannot_overwrite_newer_onboarding", "tests/payments/test_connect_corrective.py::test_callback_cannot_replace_account_with_pending_payments"],
        tenancy=["tests/payments/test_connect_configuration_conditions.py::test_self_host_platform_settings_and_onboarding_return_404", "tests/payments/test_connect_corrective.py::test_callback_redirects_verified_domain_to_single_tenant_staff_path"],
    ),
    ("admin-makerspace-payment-settings", "PATCH"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_profile_api.py::test_currency_default_creates_one_settings_row_and_is_shared_with_payment_route", "tests/payments/test_payment_locking.py::test_raw_rotation_cannot_commit_between_session_check_and_persist", "tests/payments/test_payment_settings.py::test_space_manager_updates_raw_credentials_without_secret_leakage"], "closed_or_archived": ["tests/payments/test_raw_credential_session_liveness.py::test_raw_rotation_persists_authoritatively_closed_terminal_session"]},
        roles=["tests/payments/test_payment_locking.py::test_raw_rotation_cannot_commit_between_session_check_and_persist"],
        tenancy=["tests/payments/test_payment_settings.py::test_space_manager_updates_raw_credentials_without_secret_leakage"],
    ),
    ("admin-makerspace-profile", "PATCH"): E(
        "generic",
    ),
    ("admin-makerspace-provision-subdomain", "POST"): E(
        "generic",
        states={"live": ["tests/test_saas_hosting.py::test_provision_subdomain_endpoint_requires_superadmin"]},
    ),
    ("admin-makerspace-security-lock", "DELETE"): E(
        "generic",
    ),
    ("admin-makerspace-security-lock", "PUT"): E(
        "generic",
    ),
    ("admin-makerspace-security-settings", "PATCH"): E(
        "generic",
    ),
    ("admin-makerspace-subdomain-request", "POST"): E(
        "generic",
        states={"live": ["tests/test_hosting_conditions.py::test_a_subdomain_request_is_audited_and_refused_to_non_managers"]},
    ),
    ("admin-makerspace-waiver", "PUT"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_member_verification_http.py::test_staff_reads_and_deactivates_current_waiver_module_off_with_tenant_scope", "tests/makerspaces/test_membership_offstate_http.py::test_publish_and_witness_waivers_remain_core_module_off", "tests/makerspaces/test_membership_waiver_remaining.py::test_publish_supersedes_once_duplicate_version_refuses_and_acceptance_audits_current_version"]},
        tenancy=["tests/makerspaces/test_member_verification_http.py::test_staff_reads_and_deactivates_current_waiver_module_off_with_tenant_scope"],
    ),
    ("admin-makerspaces", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_creation_wizard.py::test_creation_profile_modules_and_first_staff_are_audited_and_delivery_follows_commit", "tests/makerspaces/test_creation_wizard.py::test_invalid_setup_never_creates_a_makerspace_or_invitation", "tests/makerspaces/test_creation_wizard.py::test_invitation_feature_off_rolls_back_creation_and_never_delivers"]},
        roles=["tests/organizations/test_owner_creation_api.py::test_staff_invalid_body_is_forbidden_before_serializer_validation"],
        tenancy=["tests/organizations/test_owner_creation_api.py::test_unknown_install_profile_with_valid_org_returns_404_and_creates_nothing"],
    ),
    ("admin-membership-admission", "PATCH"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_member_number.py::test_pattern_setting_needs_member_numbers", "tests/makerspaces/test_membership_admission_api.py::test_admission_settings_rbac_foreign_plan_and_recipe_overrides", "tests/makerspaces/test_membership_consent.py::test_purposes_need_the_switch_to_change"]},
        roles=["tests/makerspaces/test_membership_admission_api.py::test_admission_settings_rbac_foreign_plan_and_recipe_overrides"],
        tenancy=["tests/makerspaces/test_membership_admission_api.py::test_admission_settings_rbac_foreign_plan_and_recipe_overrides"],
    ),
    ("admin-membership-invitations", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_membership_lifecycle_remaining.py::test_invitation_role_must_belong_to_this_space_over_http", "tests/makerspaces/test_membership_matrix_actors.py::test_a_duplicate_invitation_is_refused", "tests/makerspaces/test_membership_matrix_actors.py::test_a_space_manager_cannot_invite_someone_into_a_managing_role"]},
        roles=["tests/makerspaces/test_membership_lifecycle_remaining.py::test_invitation_role_must_belong_to_this_space_over_http", "tests/makerspaces/test_membership_matrix_actors.py::test_a_space_manager_cannot_invite_someone_into_a_managing_role"],
    ),
    ("admin-membership-invite-link-revoke", "POST"): E(
        "generic",
    ),
    ("admin-membership-invite-links", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_l4_desk.py::test_invite_link_admits_to_an_invite_only_space_until_used_up"]},
    ),
    ("admin-membership-join-requests-bulk-decide", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_l4_desk.py::test_bulk_decide_handles_each_request_on_its_own"]},
    ),
}

# FLOW-PLATFORM promotion of its seeded routes (decision 1150).
from .platform_admin_api import apply as _apply_platform  # noqa: E402

_apply_platform(EDIT_FLOW_MATRIX)


# GAP-MEMBER2 promotion of its seeded routes (decisions 1150, 1172).
from .member_gap_gmem import apply as _apply_gmem  # noqa: E402

_apply_gmem(EDIT_FLOW_MATRIX)

from .admin_api_gmem3 import apply as _gmem3; _gmem3(EDIT_FLOW_MATRIX)  # GAP-MEMBER3 (1150)  # noqa: E402,E702


# EVT-GAP-D promotion of its seeded event / volunteer / induction routes (decisions 1150, 1169).
from .evt_admin_api import apply as _apply_evt  # noqa: E402

_apply_evt(EDIT_FLOW_MATRIX)
