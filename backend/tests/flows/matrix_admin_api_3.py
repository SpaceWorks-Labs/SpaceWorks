"""Edit-flow registry for the `admin_api` module (part 3/3) (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-membership-renewal-reminders", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_l4_desk.py::test_worklist_and_one_reminder_per_member_per_day"]},
    ),
    ("admin-membership-request-approve", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/accounts/test_cross_audit_identity_recovery_cx9_wp4.py::test_closed_invitation_refuses_before_touching_proof_or_authority", "tests/accounts/test_cross_audit_identity_recovery_cx9_wp4.py::test_expired_or_exhausted_code_never_grants_a_role_and_commits_exact_failure", "tests/analytics/test_de_contract_m1f2.py::test_deployment_excludes_archived_and_reports_disabled_spaces"], "live": ["tests/accounts/test_cross_audit_identity_recovery_cx9_wp4.py::test_successful_invitation_consumes_one_proof_and_replay_cannot_regrant", "tests/admin_api/test_bridge_routes_cx11a_a1.py::test_membership_refund_suggestion_remains_readable_without_optional_rail_or_domain", "tests/admin_api/test_bridge_routes_cx11a_a1.py::test_membership_request_queue_hides_community_requests_off_and_restores_same_request"]},
        roles=["tests/accounts/test_cross_audit_identity_recovery_cx9_wp4.py::test_expired_or_exhausted_code_never_grants_a_role_and_commits_exact_failure", "tests/accounts/test_cross_audit_identity_recovery_cx9_wp4.py::test_successful_invitation_consumes_one_proof_and_replay_cannot_regrant", "tests/admin_api/test_flow_staff_cards_1_0_0.py::test_member_card_routes_role_families_and_tenancy"],
        tenancy=["tests/admin_api/test_flow_staff_cards_1_0_0.py::test_member_card_routes_role_families_and_tenancy", "tests/admin_api/test_flow_staff_desk_1_0_0.py::test_claim_code_routes_by_code_state_role_families_and_tenancy", "tests/admin_api/test_flow_staff_desk_1_0_0.py::test_membership_create_by_membership_state_role_families_and_tenancy"],
    ),
    ("admin-membership-request-changes", "POST"): E(
        "generic",
        states={"live": ["tests/parity_0120/o_b2/test_changes_loop.py::test_the_admin_and_member_routes_round_trip"]},
    ),
    ("admin-membership-request-hold", "POST"): E(
        "generic",
    ),
    ("admin-membership-request-revoke", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_membership_gating_a7_end_to_end.py::test_a_staff_invitation_can_be_declined_module_off", "tests/makerspaces/test_membership_gating_a7_end_to_end.py::test_module_off_queue_hides_community_rows_and_refuses_to_decide_them", "tests/makerspaces/test_membership_matrix_lifecycle.py::test_declining_a_join_request_records_the_note_and_is_audited"]},
    ),
    ("admin-membership-request-unhold", "POST"): E(
        "generic",
    ),
    ("admin-membership-summary", "PUT"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_l4_desk.py::test_monthly_summary_preset_and_personal_opt_out"]},
    ),
    ("admin-membership-term-approve-renewal", "POST"): E(
        "generic",
        states={"live": ["tests/review_960/test_term_actions_member_scope_960.py::test_scoped_lead_cannot_approve_the_renewal_of_an_out_of_scope_member"]},
        roles=["tests/review_960/test_term_actions_member_scope_960.py::test_scoped_lead_cannot_approve_the_renewal_of_an_out_of_scope_member"],
    ),
    ("admin-membership-waiver-witness", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_membership_offstate_http.py::test_publish_and_witness_waivers_remain_core_module_off", "tests/makerspaces/test_membership_waiver_remaining.py::test_witness_without_active_waiver_is_400_and_records_no_acceptance", "tests/makerspaces/test_waiver_and_plan_api_gaps.py::test_waiver_publishing_and_witnessing_are_core_with_the_module_off"]},
    ),
    ("admin-minor-clear", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_community_conditions_244.py::test_a_minor_profile_of_another_space_cannot_be_cleared_through_this_spaces_url"]},
        roles=["tests/makerspaces/test_community_conditions_244.py::test_a_minor_profile_of_another_space_cannot_be_cleared_through_this_spaces_url"],
        tenancy=["tests/makerspaces/test_community_conditions_244.py::test_a_minor_profile_of_another_space_cannot_be_cleared_through_this_spaces_url"],
    ),
    ("admin-minor-consent-record", "POST"): E(
        "generic",
    ),
    ("admin-minor-guardian-link", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_guardian_link_http_screens07.py::test_staff_send_the_link_again_and_the_old_one_ends"],
                "closed_or_archived": ["tests/makerspaces/test_guardian_link_http_screens07.py::test_a_resend_is_refused_when_no_link_is_needed_or_too_often"]},
        roles=["tests/makerspaces/test_guardian_link_http_screens07.py::test_staff_of_another_unit_or_space_cannot_send_the_link"],
        tenancy=["tests/makerspaces/test_guardian_link_http_screens07.py::test_staff_of_another_unit_or_space_cannot_send_the_link"],
    ),
    ("admin-minors", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_minors_consent.py::test_minor_record_route_does_not_resolve_unconnected_accounts", "tests/makerspaces/test_minors_consent.py::test_staff_and_guardian_routes_round_trip"]},
    ),
    ("admin-module-install", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_module_console.py::test_installing_pulls_in_requirements_and_reports_them", "tests/makerspaces/test_module_switch_authority.py::test_limit_gated_install_is_superadmin_only_on_the_managed_platform", "tests/makerspaces/test_module_switch_authority.py::test_space_manager_installs_and_uninstalls_on_self_host"], "closed_or_archived": ["tests/makerspaces/test_module_console.py::test_installing_the_retired_printing_key_installs_machine_service"]},
    ),
    ("admin-module-uninstall", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_module_console.py::test_a_core_module_cannot_be_uninstalled_from_the_console", "tests/makerspaces/test_module_console.py::test_a_depended_on_module_cannot_be_uninstalled_from_the_console", "tests/makerspaces/test_module_console.py::test_uninstalling_keeps_the_key_removable_and_the_data_intact"]},
        roles=["tests/makerspaces/test_module_console.py::test_a_core_module_cannot_be_uninstalled_from_the_console", "tests/makerspaces/test_module_console.py::test_a_depended_on_module_cannot_be_uninstalled_from_the_console", "tests/makerspaces/test_module_switch_authority.py::test_other_staff_cannot_switch_modules"],
    ),
    ("admin-notification-destination-rotate-secret", "POST"): E(
        "generic",
        states={"live": ["tests/integrations/test_webhook_lifecycle_quotas_cx7_p4a.py::test_webhook_disable_rotate_enable_stays_counted_and_delete_releases_capacity", "tests/parity_0120/e_b8/test_webhook_secret.py::test_rotation_keeps_old_secret_during_grace_then_drops_it", "tests/parity_0120/e_b8/test_webhook_secret.py::test_rotation_refused_for_other_channels_and_other_spaces"]},
        tenancy=["tests/parity_0120/e_b8/test_webhook_secret.py::test_rotation_refused_for_other_channels_and_other_spaces"],
    ),
    ("admin-notification-destinations", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_auth_payload_l4.py::test_login_and_me_return_identical_membership_shapes", "tests/accounts/test_auth_payload_l4.py::test_seeded_default_role_includes_metadata_and_effective_actions", "tests/api_r2/test_person_credentials.py::test_expiry_is_bounded"], "closed_or_archived": ["tests/accounts/test_auth_payload_l4.py::test_null_assigned_role_fails_closed_and_is_refused_at_commit", "tests/api_r2/test_person_credentials.py::test_revoked_and_expired_tokens_are_refused", "tests/l5_local/test_pay_links.py::test_links_refuse_charges_with_an_account_and_expired_links_are_dead"]},
        roles=["tests/accounts/test_auth_payload_l4.py::test_null_assigned_role_fails_closed_and_is_refused_at_commit", "tests/accounts/test_auth_payload_l4.py::test_seeded_default_role_includes_metadata_and_effective_actions", "tests/api_r2/test_person_credentials.py::test_platform_accounts_cannot_hold_tokens"],
        tenancy=["tests/integrations/test_destination_scope_atomicity_wpfix9.py::test_destination_unknown_or_foreign_scope_refuses_before_any_write", "tests/integrations/test_flow_member_destination_states.py::test_roles_and_tenancy_for_destination_edits", "tests/inventory/test_asset_links_cx9_wp1r3a.py::test_each_unit_link_rejects_a_foreign_body_target"],
    ),
    ("admin-notification-recipient-rules", "PUT"): E(
        "generic",
        states={"live": ["tests/parity_0120/consumable_profiles/test_job_notice_routing.py::test_the_rules_endpoint_offers_staff_events_and_refuses_member_kinds"]},
    ),
    ("admin-notification-recipients", "PATCH"): E(
        "generic",
        states={"live": ["tests/test_staff_notifications.py::test_notification_recipients_endpoint_includes_and_toggles_custom_action_roles", "tests/test_staff_notifications.py::test_notification_recipients_endpoint_lists_and_toggles"]},
        roles=["tests/test_staff_notifications.py::test_notification_recipients_endpoint_includes_and_toggles_custom_action_roles"],
    ),
    ("admin-notification-rules", "PATCH"): E(
        "generic",
        states={"live": ["tests/test_api_key_resolution_notifications_w0.py::test_api_access_catalog_preserves_defaults_and_can_be_muted_via_scoped_api"]},
    ),
    ("admin-platform-api-key-request-approve", "POST"): E(
        "generic",
        states={"live": ["tests/apiclients/test_key_lifecycle_quotas_cx7_p4a.py::test_key_approval_max_next_preserves_pending_request_and_audit"]},
    ),
    ("admin-platform-api-key-request-reject", "POST"): E(
        "generic",
    ),
    ("admin-platform-archive-request-approve", "POST"): E(
        "generic",
    ),
    ("admin-platform-archive-request-decline", "POST"): E(
        "generic",
    ),
    ("admin-platform-email-settings", "PATCH"): E(
        "generic",
        states={"live": ["tests/test_password_reset_self_service.py::test_platform_email_settings_superadmin_only_and_write_only_password"]},
    ),
    ("admin-platform-email-test", "POST"): E(
        "generic",
        states={"live": ["tests/admin_api/test_platform_email_test_local.py::test_the_test_goes_only_to_the_superadmins_own_address"]},
    ),
    ("admin-platform-payment-settings", "PATCH"): E(
        "generic",
        states={"live": ["tests/payments/test_payment_locking.py::test_connect_checkout_waits_for_platform_credential_commit", "tests/payments/test_payment_settings.py::test_superadmin_updates_platform_connect_settings_without_secret_leakage", "tests/payments/test_platform_payment_settings_validation.py::test_abandoned_connect_session_is_rechecked_before_platform_rotation"]},
        tenancy=["tests/payments/test_payment_settings.py::test_superadmin_updates_platform_connect_settings_without_secret_leakage"],
    ),
    ("admin-platform-social-auth-settings", "PATCH"): E(
        "generic",
        states={"live": ["tests/accounts/test_github_auth.py::test_settings_patch_encrypts_and_audits_without_secret_values", "tests/accounts/test_github_auth.py::test_settings_patch_refuses_github_only_lockout", "tests/accounts/test_install_login_methods.py::test_admin_readonly_fields_and_api_flags"]},
        roles=["tests/test_social_settings_api_lockout.py::test_a_non_superadmin_cannot_reach_the_settings"],
    ),
    ("admin-platform-subdomain-request-approve", "POST"): E(
        "generic",
    ),
    ("admin-platform-subdomain-request-reject", "POST"): E(
        "generic",
    ),
    ("admin-return-policy", "PATCH"): E(
        "generic",
        states={"live": ["tests/hardware_requests/test_loan_policy.py::test_policy_endpoint_answers_400_when_workflow_module_is_off", "tests/hardware_requests/test_loan_policy.py::test_policy_patch_is_scoped_audited_and_keeps_legacy_days_coherent"]},
    ),
    ("admin-space-pack", "POST"): E(
        "generic",
        states={"live": ["tests/admin_api/test_pack_census_cx9_wp1r3d.py::test_every_pack_method_enforces_builtin_role_and_platform_profile_boundary", "tests/makerspaces/test_space_pack_api.py::test_admission_import_keeps_existing_editor_bounds", "tests/makerspaces/test_space_pack_api.py::test_custom_role_import_enforces_non_escalation_and_protected_roles"]},
        roles=["tests/admin_api/test_pack_census_cx9_wp1r3d.py::test_every_pack_method_enforces_builtin_role_and_platform_profile_boundary", "tests/makerspaces/test_space_pack_api.py::test_custom_role_import_enforces_non_escalation_and_protected_roles"],
    ),
    ("admin-space-pack-profiles", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_space_pack_api.py::test_create_makerspace_applies_saved_profile_in_creation_transaction", "tests/makerspaces/test_space_pack_api.py::test_platform_profiles_are_superadmin_only_paginated_and_not_tenant_dump_data", "tests/makerspaces/test_space_pack_api.py::test_saved_profiles_refuse_missing_references_and_contradictory_policy_aliases"]},
        tenancy=["tests/makerspaces/test_space_pack_api.py::test_platform_profiles_are_superadmin_only_paginated_and_not_tenant_dump_data"],
    ),
    ("admin-volunteer-credit-void", "POST"): E(
        "generic",
    ),
    ("admin-volunteer-hours", "POST"): E(
        "generic",
    ),
    ("admin-volunteer-hours-decide", "POST"): E(
        "generic",
        states={"live": ["tests/money_modes/test_volunteer_credit.py::test_staff_and_member_routes_and_the_off_switch"]},
    ),
    ("admin-volunteer-hours-import", "POST"): E(
        "generic",
    ),
    ("admin-walk-in-file-complete", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_application_files_989.py::test_walk_in_file_routes_need_the_desk_action_and_share_the_lifecycle"]},
    ),
    ("admin-walk-in-file-presign", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_application_files_989.py::test_walk_in_file_routes_need_the_desk_action_and_share_the_lifecycle"]},
    ),
    ("makerspace-verify-domain", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/test_r1_authz_races.py::test_domain_verification_refuses_when_manager_is_revoked_after_lookup"], "live": ["tests/test_r1_authz_races.py::test_domain_verification_still_verifies_for_a_live_manager"]},
    ),
}

# Declared by backend-reds-2: the cells nothing drives yet stay UNCOVERED; `seen` lists the tests that reach the route.
_SPD = "tests/data_export/test_staff_prepared_export.py::"
EDIT_FLOW_MATRIX.update({
    ("admin-makerspace-setup-areas", "POST"): E(
        "generic",
        seen=["tests/makerspaces/test_setup_areas_web.py::test_ticking_membership_equals_the_installer",
              "tests/makerspaces/test_setup_areas_web.py::test_only_the_spaces_own_manager_may_choose_and_only_known_areas",
              "tests/makerspaces/test_setup_areas_web.py::test_a_manager_limited_to_one_unit_chooses_no_areas"],
    ),
    ("admin-member-data-export", "POST"): E(
        "generic",
        seen=[_SPD + "test_the_prepared_file_is_the_members_own_and_only_theirs",
              _SPD + "test_a_walk_ins_file_is_handed_over_by_staff_and_audited"],
    ),
    ("admin-member-data-export-download", "POST"): E(
        "generic",
        seen=[_SPD + "test_the_prepared_file_is_the_members_own_and_only_theirs",
              _SPD + "test_a_walk_ins_file_is_handed_over_by_staff_and_audited"],
    ),
    ("admin-member-erasure-record", "POST"): E("generic", seen=[_SPD + "test_a_recorded_erasure_waits_in_the_same_queue"]),
    ("report-schedule-take-over", "POST"): E(
        "generic",
        seen=["tests/operations/test_b09r7_take_over_unit.py::test_taking_over_asks_for_a_recent_sign_in"],
    ),
})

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
