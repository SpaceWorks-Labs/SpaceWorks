"""Edit-flow registry for the `admin_api` module (part 1/3) (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-api-client", "DELETE"): E(
        "generic",
        states={"live": ["tests/api_r2/test_peer_and_client_crud.py::test_revoke_reactivate_rotate_delete_are_audited", "tests/admin_api/test_api_clients_gm2c.py::test_delete_removes_the_client_audits_once_and_a_second_delete_is_404_with_no_second_audit"], "closed_or_archived": ["tests/admin_api/test_api_clients_gm2c.py::test_a_revoked_client_can_still_be_deleted_and_rotating_it_keeps_it_revoked", "tests/admin_api/test_api_clients_gm2c.py::test_delete_removes_the_client_audits_once_and_a_second_delete_is_404_with_no_second_audit"]},
        roles=["tests/admin_api/test_api_clients_gm2c.py::test_refused_callers_change_nothing_and_a_foreign_id_is_the_same_404_as_a_missing_one"],
        tenancy=["tests/admin_api/test_api_clients_gm2c.py::test_refused_callers_change_nothing_and_a_foreign_id_is_the_same_404_as_a_missing_one", "tests/test_apiclient_scope_grants.py::test_api_client_paths_hide_invisible_tenants"],
    ),
    ("admin-api-client", "PATCH"): E(
        "generic",
        states={"closed_or_archived": ["tests/accounts/test_cross_audit_identity_recovery_cx9_wp4.py::test_closed_invitation_refuses_before_touching_proof_or_authority", "tests/accounts/test_cross_audit_identity_recovery_cx9_wp4.py::test_expired_or_exhausted_code_never_grants_a_role_and_commits_exact_failure", "tests/analytics/test_de_contract_m1f2.py::test_deployment_excludes_archived_and_reports_disabled_spaces"], "live": ["tests/accounts/test_cross_audit_identity_recovery_cx9_wp4.py::test_successful_invitation_consumes_one_proof_and_replay_cannot_regrant", "tests/admin_api/test_bridge_routes_cx11a_a1.py::test_membership_refund_suggestion_remains_readable_without_optional_rail_or_domain", "tests/admin_api/test_bridge_routes_cx11a_a1.py::test_membership_request_queue_hides_community_requests_off_and_restores_same_request"]},
        roles=["tests/accounts/test_cross_audit_identity_recovery_cx9_wp4.py::test_expired_or_exhausted_code_never_grants_a_role_and_commits_exact_failure", "tests/accounts/test_cross_audit_identity_recovery_cx9_wp4.py::test_successful_invitation_consumes_one_proof_and_replay_cannot_regrant", "tests/admin_api/test_flow_staff_cards_1_0_0.py::test_member_card_routes_role_families_and_tenancy"],
        tenancy=["tests/admin_api/test_flow_staff_cards_1_0_0.py::test_member_card_routes_role_families_and_tenancy", "tests/admin_api/test_flow_staff_desk_1_0_0.py::test_claim_code_routes_by_code_state_role_families_and_tenancy", "tests/admin_api/test_flow_staff_desk_1_0_0.py::test_membership_create_by_membership_state_role_families_and_tenancy"],
    ),
    ("admin-api-client-rotate-secret", "POST"): E(
        "generic",
        states={"live": ["tests/api_r2/test_peer_and_client_crud.py::test_revoke_reactivate_rotate_delete_are_audited", "tests/apiclients/test_key_lifecycle_quotas_cx7_p4a.py::test_reactivation_max_next_and_rotation_revocation_deletion_at_capacity", "tests/apiclients/test_rotation_scope_authority.py::test_rotation_checks_existing_scope_authority"], "closed_or_archived": ["tests/admin_api/test_api_clients_gm2c.py::test_a_revoked_client_can_still_be_deleted_and_rotating_it_keeps_it_revoked"]},
        roles=["tests/admin_api/test_api_clients_gm2c.py::test_refused_callers_change_nothing_and_a_foreign_id_is_the_same_404_as_a_missing_one"],
        tenancy=["tests/admin_api/test_api_clients_gm2c.py::test_refused_callers_change_nothing_and_a_foreign_id_is_the_same_404_as_a_missing_one"],
    ),
    ("admin-api-clients", "POST"): E(
        "generic",
        states={"live": ["tests/api_r2/test_native_client_fixes.py::test_member_shop_order_list_documents_the_page_envelope", "tests/api_r2/test_native_client_fixes.py::test_public_shop_order_create_documents_optional_bearer", "tests/api_r2/test_peer_and_client_crud.py::test_revoke_reactivate_rotate_delete_are_audited"], "closed_or_archived": ["tests/api_r2/test_person_credentials.py::test_revoked_and_expired_tokens_are_refused", "tests/census/test_round9_factory_census_D02.py::test_restore_brings_the_deleted_team_back_with_its_members", "tests/census/test_round9_factory_census_D02.py::test_restore_world_holds_a_team_deleted_inside_the_undo_window"]},
        roles=["tests/api_r2/test_person_credentials.py::test_platform_accounts_cannot_hold_tokens", "tests/api_r2/test_person_credentials.py::test_staff_scope_needs_a_space_where_the_person_holds_a_role", "tests/integrations/test_flow_member_destination_states.py::test_roles_and_tenancy_for_destination_edits"],
        tenancy=["tests/integrations/test_flow_member_destination_states.py::test_roles_and_tenancy_for_destination_edits", "tests/parity_0120/bg_eraser/test_photo_batch.py::test_rbac_and_tenant_scoping", "tests/parity_0120/card_engine/test_templates_api.py::test_another_space_gets_404_a_plain_member_404_and_staff_without_the_actions_403"],
    ),
    ("admin-api-key-requests", "POST"): E(
        "generic",
        states={"live": ["tests/test_admin_api.py::test_member_can_request_api_key_without_secret_exposure", "tests/test_admin_api.py::test_member_cannot_request_api_key_for_other_makerspace"]},
        roles=["tests/test_admin_api.py::test_member_cannot_request_api_key_for_other_makerspace"],
        tenancy=["tests/test_admin_api.py::test_member_cannot_request_api_key_for_other_makerspace"],
    ),
    ("admin-api-settings", "PATCH"): E(
        "generic",
        states={"live": ["tests/test_admin_api.py::test_admin_can_clear_makerspace_integration_secrets", "tests/test_admin_api.py::test_admin_can_manage_api_integration_settings_from_api_clients_area"], "closed_or_archived": ["tests/admin_api/test_api_clients_gm2c.py::test_the_settings_route_answers_an_archived_space_like_an_unknown_one_and_writes_nothing"]},
    ),
    ("admin-bulk-bookings", "POST"): E(
        "generic",
    ),
    ("admin-bulk-event-registrations", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_clerk_harden.py::test_basic_is_preferred_when_offered", "tests/accounts/test_clerk_harden.py::test_blank_secret_uses_none_with_pkce", "tests/accounts/test_clerk_harden.py::test_blank_secret_with_an_endpoint_that_requires_one_is_refused"], "closed_or_archived": ["tests/events/test_bulk_registration_preparation.py::test_closed_second_event_fence_blames_affected_registration_and_restores", "tests/p2_chat/test_oauth_state_auth_1129.py::test_tampered_expired_and_other_space_states_are_refused_identically", "tests/test_audit_verification_api.py::test_archived_makerspaces_are_404_for_a_superadmin"]},
        roles=["tests/admin_api/test_membership_refusal_d07r11.py::test_membership_off_answers_the_surface_404_before_the_403", "tests/admin_api/test_membership_refusal_d07r11.py::test_standing_staff_without_manage_members_gets_403", "tests/test_notification_requeue_action.py::test_a_space_manager_cannot_reach_the_requeue_action"],
        tenancy=["tests/admin_api/test_membership_refusal_d07r11.py::test_membership_off_answers_the_surface_404_before_the_403", "tests/admin_api/test_membership_refusal_d07r11.py::test_no_standing_keeps_the_uniform_404", "tests/events/test_bulk_registration_preparation.py::test_batch_boundary_preserves_authorized_cross_tenant_decisions"],
    ),
    ("admin-bulk-refund-cases", "POST"): E(
        "generic",
    ),
    ("admin-bulk-requests", "POST"): E(
        "generic",
        states={"live": ["tests/completeness/test_counters_and_scope_242.py::test_bulk_decision_is_all_or_nothing_and_names_the_failing_id"]},
    ),
    ("admin-certification-grant-renew", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_certification_ui_api.py::test_member_picker_and_renewal_are_machine_type_scoped"]},
        na={"closed_or_archived": "certifications are retired: every certification route answers 410 certifications_retired to everyone", "tenancy": "certifications are retired: every certification route answers 410 certifications_retired to everyone", "roles": "certifications are retired: every certification route answers 410 certifications_retired to everyone"},
    ),
    ("admin-certification-grant-revoke", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_certification_ui_api.py::test_revoke_preserves_original_training_notes", "tests/machines/test_certifications_api.py::test_staff_api_creates_grants_and_revokes_with_audit", "tests/test_notification_review_f3.py::test_revoke_locks_only_grant_and_replay_preserves_first_actor"], "closed_or_archived": ["tests/test_notification_family_edges_f3.py::test_certification_http_edges_emit_granted_and_revoked"]},
        na={"tenancy": "certifications are retired: every certification route answers 410 certifications_retired to everyone", "roles": "certifications are retired: every certification route answers 410 certifications_retired to everyone"},
    ),
    ("admin-certification-type-detail", "DELETE"): E(
        "generic",
        states={"live": ["tests/machines/test_certifications_api.py::test_staff_api_deactivate_is_a_soft_delete"]},
        na={"closed_or_archived": "certifications are retired: every certification route answers 410 certifications_retired to everyone", "tenancy": "certifications are retired: every certification route answers 410 certifications_retired to everyone", "roles": "certifications are retired: every certification route answers 410 certifications_retired to everyone"},
    ),
    ("admin-certification-type-detail", "PATCH"): E(
        "generic",
        states={"live": ["tests/machines/test_certification_review.py::test_validity_range_refused_before_database_write", "tests/machines/test_certifications_api.py::test_staff_api_hides_and_refuses_types_for_unlinked_machine_types"]},
        na={"closed_or_archived": "certifications are retired: every certification route answers 410 certifications_retired to everyone", "tenancy": "certifications are retired: every certification route answers 410 certifications_retired to everyone", "roles": "certifications are retired: every certification route answers 410 certifications_retired to everyone"},
    ),
    ("admin-certification-type-grants", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_certification_ui_api.py::test_grant_rejects_foreign_inactive_members_and_past_expiry", "tests/machines/test_certifications_api.py::test_staff_api_creates_grants_and_revokes_with_audit", "tests/machines/test_certifications_api.py::test_staff_api_refuses_a_membership_from_another_makerspace"], "closed_or_archived": ["tests/makerspaces/test_membership_certification_defaults.py::test_grant_on_revoked_member_fails_closed_then_returns_on_reactivation_with_fixed_expiry", "tests/test_notification_family_edges_f3.py::test_certification_http_edges_emit_granted_and_revoked"]},
        na={"roles": "certifications are retired: every certification route answers 410 certifications_retired to everyone"},
        tenancy=["tests/machines/test_certification_ui_api.py::test_grant_rejects_foreign_inactive_members_and_past_expiry", "tests/machines/test_certifications_api.py::test_staff_api_refuses_a_membership_from_another_makerspace"],
    ),
    ("admin-certification-types", "POST"): E(
        "generic",
        states={"live": ["tests/machines/test_certification_review.py::test_validity_range_refused_before_database_write", "tests/machines/test_certifications_api.py::test_staff_api_creates_grants_and_revokes_with_audit", "tests/test_notification_review_f3.py::test_certification_type_audit_failure_rolls_back_creation"]},
        na={"closed_or_archived": "certifications are retired: every certification route answers 410 certifications_retired to everyone", "tenancy": "certifications are retired: every certification route answers 410 certifications_retired to everyone", "roles": "certifications are retired: every certification route answers 410 certifications_retired to everyone"},
    ),
    ("admin-community-policy", "PATCH"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_community_conditions_244.py::test_policy_patch_validates_and_is_refused_for_a_plain_manager_of_another_space"]},
        tenancy=["tests/makerspaces/test_community_conditions_244.py::test_policy_patch_validates_and_is_refused_for_a_plain_manager_of_another_space"],
    ),
    ("admin-day-pass-product", "PATCH"): E(
        "generic",
    ),
    ("admin-day-pass-product-archive", "POST"): E(
        "generic",
    ),
    ("admin-day-pass-products", "POST"): E(
        "generic",
    ),
    ("admin-email-log-retry", "POST"): E(
        "generic",
    ),
    ("admin-email-template-detail", "PATCH"): E(
        "generic",
        states={"live": ["tests/test_email_templates_api.py::test_patch_validation_override_get_and_reset", "tests/test_email_templates_api.py::test_space_manager_and_superadmin_see_both_streams_and_can_patch"], "closed_or_archived": ["tests/admin_api/test_email_routes_gm2c.py::test_a_template_already_reset_resets_again_to_the_built_in_default_and_leaves_no_row"]},
        roles=["tests/test_email_templates_api.py::test_inventory_manager_sees_only_hardware_and_cannot_touch_printing"],
        tenancy=["tests/test_email_templates_api.py::test_out_of_scope_tenant_returns_404_not_403"],
    ),
    ("admin-email-template-preview", "POST"): E(
        "generic",
    ),
    ("admin-email-template-reset", "POST"): E(
        "generic",
    ),
    ("admin-event-induction", "POST"): E(
        "generic",
        states={"live": ["tests/fixed_roles/test_api_area_scoping_0120_fixes.py::test_induction_link_needs_event_authority_as_well_as_machine_authority", "tests/machines/test_induction_supervised_l3a.py::test_induction_and_supervised_api_round_trip"]},
        roles=["tests/fixed_roles/test_api_area_scoping_0120_fixes.py::test_induction_link_needs_event_authority_as_well_as_machine_authority"],
    ),
    ("admin-event-induction-grant", "POST"): E(
        "generic",
    ),
    ("admin-event-induction-unlink", "DELETE"): E(
        "generic",
    ),
    ("admin-financial-year", "PUT"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_financial_year.py::test_invalid_month_is_refused", "tests/makerspaces/test_financial_year.py::test_it_is_never_delegable_to_a_members_manager", "tests/makerspaces/test_financial_year.py::test_space_manager_changes_it_with_two_audit_rows"]},
    ),
    ("admin-guardian-consent-revoke", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/makerspaces/test_minor_consent_history.py::test_consent_history_lists_every_consent_and_an_older_live_one_can_be_revoked"]},
    ),
    ("admin-guardian-terms", "POST"): E(
        "generic",
    ),
    ("admin-guest-certification-revoke", "POST"): E(
        "generic",
        na={"live": "certifications are retired: every certification route answers 410 certifications_retired to everyone", "closed_or_archived": "certifications are retired: every certification route answers 410 certifications_retired to everyone", "tenancy": "certifications are retired: every certification route answers 410 certifications_retired to everyone", "roles": "certifications are retired: every certification route answers 410 certifications_retired to everyone"},
    ),
    ("admin-guest-invitation-withdraw", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_guest_staff_invites_2292.py::test_a_withdrawn_offer_and_one_whose_sender_lost_the_role_cannot_be_accepted"],
                "closed_or_archived": ["tests/makerspaces/test_guest_staff_invites_2292.py::test_a_withdrawn_offer_and_one_whose_sender_lost_the_role_cannot_be_accepted"]},
        roles=["tests/makerspaces/test_guest_staff_invites_2292.py::test_anonymous_callers_are_refused_on_every_invitation_route", "tests/makerspaces/test_guest_staff_invites_2292.py::test_another_spaces_manager_and_a_plain_member_reach_no_invitation"],
        tenancy=["tests/makerspaces/test_guest_staff_invites_2292.py::test_another_spaces_manager_and_a_plain_member_reach_no_invitation"],
    ),
    ("admin-guest-pass-policy", "PATCH"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_guest_pass_api.py::test_every_staff_route_is_404_while_the_capability_is_off", "tests/makerspaces/test_guest_pass_api.py::test_staff_issue_list_policy_and_revoke_round_trip", "tests/parity_0120/fixes/test_waiver_gate_policy.py::test_other_fields_are_400_while_passes_are_off"]},
        roles=["tests/makerspaces/test_guest_pass_api.py::test_every_staff_route_is_404_while_the_capability_is_off"],
        tenancy=["tests/makerspaces/test_guest_pass_api.py::test_every_staff_route_is_404_while_the_capability_is_off"],
    ),
    ("admin-guest-pass-revoke", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_guest_pass_api.py::test_staff_issue_list_policy_and_revoke_round_trip"], "closed_or_archived": ["tests/makerspaces/test_guest_pass_conditions_244.py::test_a_pass_of_another_space_cannot_be_revoked_through_this_spaces_url"]},
        roles=["tests/makerspaces/test_guest_pass_conditions_244.py::test_a_pass_of_another_space_cannot_be_revoked_through_this_spaces_url"],
        tenancy=["tests/makerspaces/test_guest_pass_conditions_244.py::test_a_pass_of_another_space_cannot_be_revoked_through_this_spaces_url"],
    ),
    ("admin-guest-pass-sale", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_guest_pass_conditions_244.py::test_desk_sale_is_404_while_only_day_passes_is_off_but_issue_still_works"]},
        tenancy=["tests/makerspaces/test_guest_pass_conditions_244.py::test_desk_sale_is_404_while_only_day_passes_is_off_but_issue_still_works"],
    ),
    ("admin-guest-pass-waiver", "POST"): E(
        "generic",
    ),
    ("admin-guest-passes", "POST"): E(
        "generic",
        states={"live": ["tests/admin_api/test_deep_ux3_queue_filters.py::test_guest_pass_desk_selects_one_pass_by_id_within_the_space", "tests/admin_api/test_fix955_findings.py::test_guest_pass_sponsor_must_belong_to_this_space", "tests/makerspaces/test_guest_pass_api.py::test_holder_sees_only_their_own_passes_and_must_accept_the_waiver_explicitly"], "closed_or_archived": ["tests/makerspaces/test_guest_pass_conditions_244.py::test_a_pass_of_another_space_cannot_be_revoked_through_this_spaces_url"]},
        roles=["tests/makerspaces/test_guest_pass_api.py::test_staff_cannot_name_another_tenants_account_by_id", "tests/makerspaces/test_guest_pass_conditions_244.py::test_a_pass_of_another_space_cannot_be_revoked_through_this_spaces_url", "tests/makerspaces/test_guest_pass_conditions_244.py::test_desk_list_and_issue_follow_manage_members_for_every_built_in_role"],
        tenancy=["tests/makerspaces/test_guest_pass_api.py::test_staff_cannot_name_another_tenants_account_by_id", "tests/makerspaces/test_guest_pass_conditions_244.py::test_a_pass_of_another_space_cannot_be_revoked_through_this_spaces_url", "tests/makerspaces/test_guest_pass_conditions_244.py::test_desk_sale_is_404_while_only_day_passes_is_off_but_issue_still_works"],
    ),
    ("admin-inventory-image", "DELETE"): E(
        "generic",
    ),
    ("admin-inventory-image", "POST"): E(
        "generic",
    ),
    ("admin-inventory-image", "PUT"): E(
        "generic",
    ),
    ("admin-invitation-request-decline", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_invitation_requests.py::test_staff_queue_invites_declines_and_is_scoped"]},
    ),
    ("admin-invitation-request-invite", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_invitation_requests.py::test_staff_queue_invites_declines_and_is_scoped"]},
    ),
    ("admin-machine-access", "POST"): E(
        "generic",
        states={"live": ["tests/parity_0120/machine_access/test_api.py::test_machine_manager_only_sees_and_grants_inside_scope", "tests/parity_0120/machine_access/test_api.py::test_space_manager_grants_lists_and_revokes_over_http"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-access-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-access-revoke", "POST"): E(
        "generic",
        states={"live": ["tests/parity_0120/machine_access/test_api.py::test_cross_tenant_is_a_404_and_a_member_is_refused", "tests/parity_0120/machine_access/test_api.py::test_space_manager_grants_lists_and_revokes_over_http", "tests/parity_0120/machine_access/test_space_scoping_336k.py::test_revoking_a_grant_outside_the_machine_scope_is_a_404_and_changes_nothing"]},
        tenancy=["tests/parity_0120/machine_access/test_api.py::test_cross_tenant_is_a_404_and_a_member_is_refused", "tests/parity_0120/machine_access/test_space_scoping_336k.py::test_revoking_a_grant_outside_the_machine_scope_is_a_404_and_changes_nothing"],
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-access-revoke-POST]"],
    ),
    ("admin-machine-consumable-detail", "DELETE"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-consumable-detail-DELETE]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-consumables", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-consumables-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-consumption-log", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-consumption-log-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-document-detail", "DELETE"): E(
        "generic",
        states={"live": ["tests/test_machines.py::test_machine_documents_presign_finalize_list_url_delete_and_reuse_guard"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-document-detail-DELETE]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-document-presign", "POST"): E(
        "generic",
        states={"live": ["tests/test_machines.py::test_machine_documents_presign_finalize_list_url_delete_and_reuse_guard", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-document-presign-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-documents", "POST"): E(
        "generic",
        states={"live": ["tests/census/test_completion_storage_http_D06.py::test_storage_http_failure_keeps_all_domain_rows", "tests/test_machines.py::test_machine_documents_presign_finalize_list_url_delete_and_reuse_guard"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-documents-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-downtime", "PATCH"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-downtime-PATCH]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-error-logs", "POST"): E(
        "generic",
        states={"live": ["tests/test_machines.py::test_machine_error_logs_create_list_and_validate_severity", "tests/test_machines.py::test_operator_access_levels_bound_operate_and_manage_actions"], "closed_or_archived": ["tests/test_machines.py::test_retired_machine_is_offline_rejects_mutations_and_has_no_delete_route"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-error-logs-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-image", "DELETE"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-image-DELETE]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-image", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-image-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-image", "PUT"): E(
        "generic",
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-image-PUT]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-job-assign", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-job-assign-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-job-batch-complete", "POST"): E(
        "generic",
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-job-batch-complete-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-job-batch-start", "POST"): E(
        "generic",
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-job-batch-start-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-job-queue-now", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-job-queue-now-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-job-quote", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-job-quote-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-job-reorder", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-job-reorder-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-job-request-changes", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-job-request-changes-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-job-uncollected", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-job-uncollected-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-job-urgent", "POST"): E(
        "generic",
        states={"live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-job-urgent-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-open-access", "PATCH"): E(
        "generic",
        states={"live": ["tests/parity_0120/machine_access/test_api.py::test_open_to_all_toggle_is_audited_and_scoped", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-open-access-PATCH]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-operator-detail", "DELETE"): E(
        "generic",
        states={"closed_or_archived": ["tests/test_machines.py::test_remove_operator_rejected_on_retired_machine", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "live": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-operator-detail-DELETE]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
    ("admin-machine-operator-detail", "PATCH"): E(
        "generic",
        states={"live": ["tests/test_machines.py::test_operator_access_levels_bound_operate_and_manage_actions", "tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"], "closed_or_archived": ["tests/flows/test_sweep_states_machines_gmach.py::test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-machine-operator-detail-PATCH]"],
        tenancy=["tests/flows/test_sweep_tenancy_machines_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route"],
    ),
}

# FLOW-PLATFORM promotion of its seeded routes (decision 1150).
from .platform_admin_api import apply as _apply_platform  # noqa: E402

_apply_platform(EDIT_FLOW_MATRIX)

# GAP-LEND2 promotion of its seeded inventory-image / guest-pass / bulk routes (decision 1150).
from .lend2_admin_api import apply as _apply_lend2  # noqa: E402

_apply_lend2(EDIT_FLOW_MATRIX)


# GAP-MEMBER2 promotion of its seeded routes (decisions 1150, 1172).
from .member_gap_gmem import apply as _apply_gmem  # noqa: E402

_apply_gmem(EDIT_FLOW_MATRIX)

from .admin_api_gmem3 import apply as _gmem3; _gmem3(EDIT_FLOW_MATRIX)  # GAP-MEMBER3 (1150)  # noqa: E402,E702


# EVT-GAP-D promotion of its seeded event / volunteer / induction routes (decisions 1150, 1169).
from .evt_admin_api import apply as _apply_evt  # noqa: E402

_apply_evt(EDIT_FLOW_MATRIX)
