"""Edit-flow registry for the `makerspaces` module (part 1/3) (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-kiosk-station-detail", "DELETE"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_kiosk_stations.py::test_rotation_and_disable_invalidate_the_session_and_leases"]},
    ),
    ("admin-kiosk-station-list-create", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p1_constraints.py::test_additional_role_delete_revalidates_old_user", "tests/account_split/test_p1_constraints.py::test_additional_role_membership_reassignment_checks_both_users", "tests/account_split/test_p1_constraints.py::test_additional_role_rewrite_can_be_temporarily_invalid"], "closed_or_archived": ["tests/account_split/test_p4_backup_shells.py::test_ordinary_connection_cannot_reverse_a_retired_staff_shell", "tests/accounts/test_account_deletion.py::test_stage_a_cancels_open_applications_as_applicant", "tests/accounts/test_account_deletion_blockers.py::test_open_applications_are_closed_by_deletion_instead_of_becoming_blockers"]},
        roles=["tests/account_split/test_p1_constraints.py::test_additional_role_delete_revalidates_old_user", "tests/account_split/test_p1_constraints.py::test_additional_role_membership_reassignment_checks_both_users", "tests/account_split/test_p1_constraints.py::test_additional_role_rewrite_can_be_temporarily_invalid"],
        tenancy=["tests/account_split/test_sweep_g3_admin_scope.py::test_mixed_account_bulk_action_checks_only_actual_staff_tenants", "tests/account_split/test_sweep_g3_admin_scope.py::test_user_rows_and_plain_foreign_key_widgets_hide_inaccessible_staff", "tests/accounts/saved_details/test_foreign_census_cx9_wp4r3a.py::test_every_addressed_provider_method_has_identical_foreign_and_missing_refusals"],
    ),
    ("admin-kiosk-station-reveal", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_kiosk_stations.py::test_create_rotate_reveal_are_no_store_audited_and_kind_bounded"]},
    ),
    ("admin-kiosk-station-rotate", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_kiosk_stations.py::test_create_rotate_reveal_are_no_store_audited_and_kind_bounded", "tests/makerspaces/test_kiosk_stations.py::test_rotation_and_disable_invalidate_the_session_and_leases"]},
    ),
    ("admin-lost-found", "POST"): E(
        "generic",
    ),
    ("admin-lost-found-claim", "POST"): E(
        "generic",
    ),
    ("admin-lost-found-claim-decline", "POST"): E(
        "generic",
        states={"live": ["tests/review_984/test_fixes_ops_review984.py::test_staff_can_decline_a_claim_request_and_the_next_member_may_ask"]},
    ),
    ("admin-lost-found-dispose", "POST"): E(
        "generic",
    ),
    ("admin-lost-found-item", "PATCH"): E(
        "generic",
    ),
    ("admin-makerspace-public-closed-notice", "PUT"): E(
        "generic",
    ),
    ("admin-makerspace-public-stats-settings", "PATCH"): E(
        "generic",
    ),
    ("admin-makerspace-public-stats-settings", "PUT"): E(
        "generic",
    ),
    ("admin-member-card-email", "POST"): E(
        "generic",
        states={"live": ["tests/l3_local/test_member_cards_l3.py::test_email_module_off_blocks_card_email", "tests/l3_local/test_member_cards_l3.py::test_staff_download_pdf_and_png_and_email_cooldown"]},
    ),
    ("admin-member-card-photo-request", "POST"): E(
        "generic",
        states={"live": ["tests/l3_gap/test_staff_photo.py::test_staff_set_a_member_card_photo_and_it_resolves_the_open_request", "tests/l3_local/test_member_cards_l3.py::test_photo_request_keeps_the_card_valid_and_resolves_on_new_photo"]},
    ),
    ("admin-member-card-photo-review", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_join_d_card_photo.py::test_photo_review_resolves_its_makerspace_for_a_native_staff_session", "tests/makerspaces/test_join_d_card_photo.py::test_reject_needs_a_note_removes_the_bytes_and_shows_the_note_to_the_holder", "tests/makerspaces/test_join_d_card_photo.py::test_review_refuses_other_spaces_missing_action_and_out_of_unit_managers"]},
        tenancy=["tests/makerspaces/test_join_d_card_photo.py::test_review_refuses_other_spaces_missing_action_and_out_of_unit_managers"],
    ),
    ("admin-member-card-presence", "POST"): E(
        "generic",
    ),
    ("admin-member-card-settings", "PUT"): E(
        "generic",
        states={"live": ["tests/l3_local/test_member_cards_l3.py::test_settings_go_through_settings_authority"]},
    ),
    ("admin-platform-space-capability-purge", "POST"): E(
        "generic",
    ),
    ("admin-settings-authority-grants", "PUT"): E(
        "generic",
    ),
    ("admin-settings-authority-locks", "PUT"): E(
        "generic",
    ),
    ("admin-showcase-hide", "DELETE"): E(
        "generic",
    ),
    ("admin-showcase-hides", "POST"): E(
        "generic",
        states={"live": ["tests/showcase/test_directory.py::test_hide_is_idempotent", "tests/showcase/test_directory.py::test_hide_refusals"]},
    ),
    ("command", "apply_setup_areas"): E(
        "Command",
        seen=["tests/makerspaces/test_setup_areas.py::test_stdin_only_and_unknown_area"],
    ),
    ("command", "claim_default_handles"): E(
        "Command",
    ),
    ("command", "install_module"): E(
        "Command",
        seen=["tests/makerspaces/test_module_install.py::test_install_and_uninstall_commands_round_trip"],
    ),
    ("command", "list_modules"): E(
        "Command",
        seen=["tests/makerspaces/test_module_install.py::test_commands_reject_an_unknown_makerspace_and_an_ambiguous_default", "tests/makerspaces/test_module_install.py::test_list_modules_command_shows_every_module", "tests/makerspaces/test_request_access.py::test_list_modules_json_reports_installed_keys_and_request_access", "tests/test_host_setup_areas_behavior.py::SetupAreaHostTests::test_all_mode_keeps_telegram_exclusion_and_confirms_removal"],
    ),
    ("command", "preview_fixed_roles"): E(
        "Command",
        roles=["tests/fixed_roles/test_preview_command.py::test_json_contains_structured_per_membership_scope_evidence", "tests/fixed_roles/test_preview_command.py::test_preview_prints_refusal_before_membership_outcomes"],
        seen=["tests/fixed_roles/test_preview_command.py::test_json_contains_structured_per_membership_scope_evidence", "tests/fixed_roles/test_preview_command.py::test_preview_prints_refusal_before_membership_outcomes"],
    ),
    ("command", "purge_module_data"): E(
        "Command",
        states={"run": ["tests/makerspaces/test_purge_preflight_and_archive_impact.py::test_yes_still_runs_the_preflight_before_purging"]},
        seen=["tests/makerspaces/test_purge_preflight_and_archive_impact.py::test_preflight_prints_and_deletes_nothing", "tests/makerspaces/test_purge_preflight_and_archive_impact.py::test_preflight_refuses_an_installed_module"],
    ),
    ("command", "recompute_storage"): E(
        "Command",
        states={"run": ["tests/data_export/test_runner.py::test_archive_is_charged_released_collected_and_recomputed"]},
        tenancy=["tests/test_storage_reconciler_gaps.py::test_recompute_storage_counts_maintenance_documents"],
        seen=["tests/accounts/test_purge_storage_reconciliation.py::test_reconciliation_keeps_pending_images_reserved_until_quota_release", "tests/events/test_lane_e_retention.py::test_storage_reconciler_counts_promoted_artwork_once", "tests/evidence/test_storage_recompute_cx7_p5.py::test_recompute_keeps_unconverted_evidence_in_the_reservation_only", "tests/public_pages/test_review_r1_regressions.py::test_recompute_counts_live_maker_assets_once_and_keeps_pending_debt", "tests/test_managed_limits_enforcement.py::test_recompute_storage_leaves_usage_unchanged_while_cleanup_is_in_progress"],
    ),
    ("command", "reconcile_selfhost_domains"): E(
        "Command",
        seen=["tests/test_frontend_domain.py::test_reconcile_command_promotes_selfhost_domains"],
    ),
    ("command", "refresh_github_contributions"): E(
        "Command",
        states={"run": ["tests/makerspaces/test_membership_profile_remaining.py::test_github_command_skips_fresh_profiles_and_continues_after_unavailable_profile"]},
    ),
    ("command", "setup_instance"): E(
        "Command",
        states={"run": ["tests/accounts/test_install_login_methods.py::test_setup_rerun_ignores_obsolete_environment", "tests/cloud/runtime/test_managed_admission.py::test_release_executes_confirmed_setup_and_rerun_preserves_account", "tests/cloud/runtime/test_managed_admission.py::test_setup_failure_aborts_release_before_grants"]},
        seen=["tests/account_split/test_p1_creation.py::test_setup_instance_declares_platform_and_refuses_promotion", "tests/account_split/test_p6_acceptance_gaps.py::test_setup_and_installer_environment_create_separate_platform_operator", "tests/accounts/test_install_login_methods.py::test_setup_applies_only_on_first_creation", "tests/accounts/test_install_login_methods.py::test_setup_rejects_invalid_install_choices", "tests/accounts/test_install_login_methods.py::test_setup_uses_shared_stranding_guard"],
    ),
    ("command", "suggest_tombstones"): E(
        "Command",
        tenancy=["tests/makerspaces/test_lean_profiles.py::test_suggest_tombstones_never_proposes_an_app_a_tenant_still_uses"],
        seen=["tests/makerspaces/test_lean_profiles.py::test_suggest_tombstones_names_apps_no_makerspace_uses", "tests/makerspaces/test_lean_profiles.py::test_suggest_tombstones_never_proposes_an_app_a_tenant_still_uses"],
    ),
    ("command", "uninstall_module"): E(
        "Command",
        seen=["tests/makerspaces/test_module_install.py::test_install_and_uninstall_commands_round_trip", "tests/makerspaces/test_module_install.py::test_uninstall_command_surfaces_a_refusal_as_a_command_error"],
    ),
    ("control-action", "makerspaces.makerspace.approve_archive_requests"): E(
        "AdminAction",
        seen=["tests/governance/test_gov_lifecycle_admin.py::test_lifecycle_selection_and_direct_confirmation_need_recent_proof", "tests/governance/test_gov_lifecycle_admin.py::test_recent_platform_operator_can_review_hidden_request_from_slim_list", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_lifecycle_selection_and_direct_confirmation_need_recent_proof", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_recent_platform_operator_can_review_hidden_request_from_slim_list", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_slim_list_and_pending_review_disclose_governance_only"],
    ),
    ("control-action", "makerspaces.makerspace.archive_makerspaces"): E(
        "AdminAction",
        seen=["tests/governance/test_gov_lifecycle_admin.py::test_lifecycle_selection_and_direct_confirmation_need_recent_proof", "tests/governance/test_gov_lifecycle_admin.py::test_recent_platform_operator_can_archive_unarchive_and_purge_hidden_row", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_lifecycle_selection_and_direct_confirmation_need_recent_proof", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_recent_platform_operator_can_archive_unarchive_and_purge_hidden_row", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_slim_list_and_pending_review_disclose_governance_only"],
    ),
    ("control-action", "makerspaces.makerspace.cancel_makerspace_schedules"): E(
        "AdminAction",
    ),
    ("control-action", "makerspaces.makerspace.decline_archive_requests"): E(
        "AdminAction",
        seen=["tests/governance/test_gov_lifecycle_admin.py::test_lifecycle_selection_and_direct_confirmation_need_recent_proof", "tests/governance/test_gov_lifecycle_admin.py::test_recent_platform_operator_can_review_hidden_request_from_slim_list", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_lifecycle_selection_and_direct_confirmation_need_recent_proof", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_recent_platform_operator_can_review_hidden_request_from_slim_list", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_slim_list_and_pending_review_disclose_governance_only"],
    ),
    ("control-action", "makerspaces.makerspace.lift_read_only_makerspaces"): E(
        "AdminAction",
    ),
    ("control-action", "makerspaces.makerspace.purge_makerspaces"): E(
        "AdminAction",
        seen=["tests/governance/test_gov_lifecycle_admin.py::test_lifecycle_selection_and_direct_confirmation_need_recent_proof", "tests/governance/test_gov_lifecycle_admin.py::test_recent_platform_operator_can_archive_unarchive_and_purge_hidden_row", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_lifecycle_selection_and_direct_confirmation_need_recent_proof", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_recent_platform_operator_can_archive_unarchive_and_purge_hidden_row", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_slim_list_and_pending_review_disclose_governance_only"],
    ),
    ("control-action", "makerspaces.makerspace.read_only_makerspaces"): E(
        "AdminAction",
    ),
    ("control-action", "makerspaces.makerspace.suspend_makerspaces"): E(
        "AdminAction",
    ),
    ("control-action", "makerspaces.makerspace.unarchive_makerspaces"): E(
        "AdminAction",
        seen=["tests/governance/test_gov_lifecycle_admin.py::test_lifecycle_selection_and_direct_confirmation_need_recent_proof", "tests/governance/test_gov_lifecycle_admin.py::test_recent_platform_operator_can_archive_unarchive_and_purge_hidden_row", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_lifecycle_selection_and_direct_confirmation_need_recent_proof", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_recent_platform_operator_can_archive_unarchive_and_purge_hidden_row", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_slim_list_and_pending_review_disclose_governance_only"],
    ),
    ("control-action", "makerspaces.makerspace.unsuspend_makerspaces"): E(
        "AdminAction",
    ),
    ("control-action", "makerspaces.makerspacearchiverequest.approve_selected"): E(
        "AdminAction",
        seen=["tests/governance/test_gov_lifecycle_admin.py::test_ordinary_delete_and_request_admin_direct_confirmation_require_step_up", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_ordinary_delete_and_request_admin_direct_confirmation_require_step_up", "tests/makerspaces/test_archive_request_admin.py::test_control_approve_action_confirms_impact_before_archiving", "tests/operations/test_stocktake_admin_refusals_r1.py::test_invalid_admin_bulk_action_redirects_with_one_error_and_no_mutation", "tests/stage4/test_s4b_archive_confirmations.py::test_existing_confirmation_paths_include_real_impact"],
    ),
    ("control-action", "makerspaces.makerspacearchiverequest.decline_selected"): E(
        "AdminAction",
        seen=["tests/governance/test_gov_lifecycle_admin.py::test_ordinary_delete_and_request_admin_direct_confirmation_require_step_up", "tests/legacy_worktree_imports/governance/test_gov_lifecycle_admin.py::test_ordinary_delete_and_request_admin_direct_confirmation_require_step_up", "tests/makerspaces/test_archive_request_admin.py::test_control_decline_action_requires_and_records_note"],
    ),
    ("control-action", "makerspaces.subdomainrequest.approve_and_provision"): E(
        "AdminAction",
        seen=["tests/test_subdomain_approval.py::test_approve_provisions_platform_subdomain_and_records_decision", "tests/test_subdomain_approval.py::test_approve_rolls_back_when_label_was_taken_after_request", "tests/test_subdomain_approval.py::test_approve_skips_already_decided_request", "tests/test_subdomain_approval.py::test_approve_skips_makerspace_that_already_has_platform_subdomain", "tests/test_subdomain_approval.py::test_resolution_succeeds_when_requester_has_no_email"],
    ),
    ("control-action", "makerspaces.subdomainrequest.reject_selected"): E(
        "AdminAction",
        seen=["tests/hosting_requests/test_control_admin.py::test_accept_and_reject_route_through_the_workflow", "tests/test_hardware_admin_actions.py::test_the_bulk_accept_and_reject_actions_no_longer_exist", "tests/test_subdomain_approval.py::test_reject_records_decision_without_provisioning_domain", "tests/test_subdomain_approval.py::test_resolution_succeeds_when_requester_has_no_email"],
    ),
    ("kiosk-station-operator-lease", "DELETE"): E(
        "generic",
    ),
    ("kiosk-station-operator-lease", "POST"): E(
        "generic",
        states={"live": ["tests/census/test_connections_census_D13_r6_kiosk.py::test_online_command_route_refuses_direct_operations_with_self_checkout_off_and_restores_them", "tests/hardware_requests/test_kiosk_offline_scope.py::test_operator_lease_exposes_exact_human_and_session_scope_no_store", "tests/hardware_requests/test_kiosk_online.py::test_assign_box_delegates_to_the_workflow_and_derives_tenant_from_station"], "closed_or_archived": ["tests/hardware_requests/test_kiosk_online.py::test_revoked_role_blocks_the_next_command_before_lease_expiry", "tests/hardware_requests/test_kiosk_online.py::test_unknown_kind_version_missing_lease_and_other_user_fail_closed"]},
        roles=["tests/hardware_requests/test_kiosk_online.py::test_revoked_role_blocks_the_next_command_before_lease_expiry", "tests/hardware_requests/test_kiosk_online.py::test_scanner_station_cannot_run_handover_commands"],
        tenancy=["tests/hardware_requests/test_kiosk_online.py::test_assign_box_delegates_to_the_workflow_and_derives_tenant_from_station", "tests/hardware_requests/test_kiosk_online.py::test_resolve_qr_is_scoped_to_the_station_tenant_and_audited_as_the_user", "tests/hardware_requests/test_kiosk_online.py::test_work_package_is_minimal_tenant_scoped_and_audited"],
    ),
    ("kiosk-station-session", "DELETE"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_kiosk_stations.py::test_session_delete_records_revocation_and_revokes_leases"]},
    ),
    ("kiosk-station-session", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_mfa_device.py::test_pending_mfa_revalidates_identity_and_live_account", "tests/accounts/test_account_restore_social_m1d.py::test_accounts_with_email_or_phone_must_use_their_recovery_channel", "tests/accounts/test_account_restore_social_m1d.py::test_fresh_linked_signin_restores_social_only_account_without_linking_or_sessions"], "closed_or_archived": ["tests/accounts/test_merge_proofs.py::test_resend_replaces_codes_and_cancel_ends_the_intent", "tests/bookings/test_booking_schedule_policy.py::test_dated_closed_day_refuses_create_and_approval", "tests/census/test_lock_watch_census_D07.py::test_waiter_behind_the_test_connection_is_cancelled_and_reported"]},
        roles=["tests/accounts/test_account_restore_social_m1d.py::test_no_second_factor_means_missing_stale_or_invalid_provider_auth_time_cannot_restore", "tests/accounts/test_native_github_0120.py::test_existing_grant_state_cannot_be_finished_by_another_device", "tests/accounts/test_oidc_browser_protocol_p7.py::test_successful_state_cannot_be_replayed"],
        tenancy=["tests/backup/test_station_credentials_restore.py::test_a_per_space_revocation_leaves_other_spaces_working", "tests/comp4/test_membership_freeze.py::test_refusals_403_404_and_switch_off", "tests/events/test_staff_grant_oidc_browser.py::test_staff_oidc_refuses_disabled_tenant_and_inactive_account"],
    ),
    ("makerspace-public-page-asset", "DELETE"): E(
        "generic",
    ),
    ("makerspace-public-page-assets", "POST"): E(
        "generic",
    ),
    ("makerspace-public-page-editor", "PUT"): E(
        "generic",
    ),
    ("makerspace-public-page-handle", "DELETE"): E(
        "generic",
    ),
    ("makerspace-public-page-handle", "PUT"): E(
        "generic",
    ),
    ("makerspace-public-page-preview", "POST"): E(
        "generic",
    ),
    ("makerspace-public-page-publish", "POST"): E(
        "generic",
    ),
    ("makerspace-public-page-unpublish", "POST"): E(
        "generic",
    ),
    ("makerspaces_makerspace_capability_purge", "*"): E(
        "generic",
    ),
    ("makerspaces_makerspace_create_staff_account", "*"): E(
        "generic",
    ),
    ("makerspaces_makerspace_security", "*"): E(
        "generic",
    ),
    ("member-account-cancel", "POST"): E(
        "generic",
    ),
    ("member-account-leave", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_membership_push_revoke_m1g.py::test_departure_deactivates_only_users_push_in_departed_makerspace"]},
    ),
    ("member-account-renewal", "POST"): E(
        "generic",
    ),
    ("member-account-renewal-photo", "POST"): E(
        "generic",
    ),
    ("member-admission-cancel", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/makerspaces/test_membership_admission_api.py::test_applicant_cancellation_ownership_and_module_off_400"]},
    ),
}

from .makerspaces_gmem3 import apply as _gmem3; _gmem3(EDIT_FLOW_MATRIX)  # GAP-MEMBER3 (1150)  # noqa: E402,E702
