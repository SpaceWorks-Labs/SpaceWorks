"""Edit-flow registry for the `accounts` module (part 2/2) (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("control-action", "accounts.user.restore_access"): E(
        "AdminAction",
        seen=["tests/stage4/test_s4d_access_writers.py::test_control_bulk_writers_refuse_mixed_lifecycle_targets"],
    ),
    ("control-action", "accounts.user.restrict_access"): E(
        "AdminAction",
        seen=["tests/stage4/test_s4d_access_writers.py::test_control_bulk_writers_refuse_mixed_lifecycle_targets"],
    ),
    ("control-mfa", "*"): E(
        "generic",
        states={"live": ["tests/accounts/test_deployment_app_identity_fg.py::test_control_name_edit_preserves_encrypted_credentials_and_audits", "tests/accounts/test_mfa_enforcement.py::test_control_password_session_cannot_reach_admin_until_mfa_and_recovers_safely", "tests/accounts/test_mfa_platform_switch.py::test_enrolled_control_bypass_requires_verification_after_reenable"]},
        roles=["tests/accounts/test_mfa_enforcement.py::test_control_password_session_cannot_reach_admin_until_mfa_and_recovers_safely"],
    ),
    ("control-reauthentication", "*"): E(
        "generic",
        states={"live": ["tests/accounts/test_reauthentication_control_links.py::test_link_admin_posts_require_recent_control_proof", "tests/accounts/test_reauthentication_control_password.py::test_custom_user_password_change_requires_recent_control_proof"]},
    ),
    ("device-attestation-challenge", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_member_auth.py::test_signup_and_duplicate_only_use_member_identity", "tests/account_split/test_p2_mfa_device.py::test_native_password_rejection_preserves_axes_failure_accounting", "tests/accounts/test_account_issuance_races.py::test_native_signin_waits_for_user_without_holding_refresh_registration"], "closed_or_archived": ["tests/accounts/test_native_app_registration.py::test_revoked_registration_immediately_blocks_access_and_device_refresh", "tests/accounts/test_reauth_proof_m1d.py::test_attested_device_proof_is_family_bound_and_revoked_on_deletion", "tests/events/test_photo_source_admission_r31_cx11a.py::test_requested_source_off_or_revoked_refuses_before_preparation_writes_and_receipt_replay"]},
        roles=["tests/accounts/test_device_staff_grants.py::test_step_up_refused_without_staff_role", "tests/accounts/test_device_superadmin_guard_m1a.py::test_kind_cannot_change_after_device_issuance", "tests/accounts/test_device_superadmin_guard_m1a.py::test_nonmember_phone_identity_cannot_start_a_native_consumer_login"],
        tenancy=["tests/accounts/test_member_registration_m1.py::test_confirm_expiry_attempt_limit_and_foreign_safety", "tests/accounts/test_native_settings_mfa_link.py::test_device_link_rejects_foreign_web_and_wrong_platform_nonces", "tests/events/test_lane_g_review_regressions.py::test_native_partner_calendar_uses_participation_tenant_and_exact_owner"],
    ),
    ("device-login", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_mfa_device.py::test_native_old_password_cannot_pass_a_concurrent_reset", "tests/account_split/test_p2_mfa_device.py::test_native_password_rejection_preserves_axes_failure_accounting", "tests/accounts/test_account_issuance_races.py::test_native_signin_waits_for_user_without_holding_refresh_registration"], "closed_or_archived": ["tests/accounts/test_native_app_registration.py::test_revoked_registration_immediately_blocks_access_and_device_refresh", "tests/accounts/test_reauth_proof_m1d.py::test_attested_device_proof_is_family_bound_and_revoked_on_deletion", "tests/events/test_photo_source_admission_r31_cx11a.py::test_requested_source_off_or_revoked_refuses_before_preparation_writes_and_receipt_replay"]},
        roles=["tests/account_split/test_p2_mfa_device.py::test_native_old_password_cannot_pass_a_concurrent_reset", "tests/accounts/test_device_staff_grants.py::test_staff_authority_without_a_role_is_refused", "tests/accounts/test_device_staff_grants.py::test_step_up_refused_without_staff_role"],
        tenancy=["tests/accounts/test_device_staff_grants.py::test_password_staff_login_needs_mfa_and_issues_fixed_tenant_grant", "tests/accounts/test_native_settings_mfa_link.py::test_device_link_rejects_foreign_web_and_wrong_platform_nonces", "tests/accounts/test_reconciliation_sessions.py::test_native_password_resolution_honors_explicit_kind_and_fixed_tenant"],
    ),
    ("device-logout", "POST"): E(
        "generic",
        states={"live": ["tests/api_r2/test_restricted_own_charges_0120.py::test_native_member_grant_reads_and_pays_own_charges_and_signs_out", "tests/stage4/test_s4c_logout.py::test_device_logout_ignores_refresh_validity_and_keeps_browser_sessions"]},
    ),
    ("device-passkey-login", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_native_passkey_notice_refusal.py::test_rejected_native_passkey_does_not_queue_any_security_notice", "tests/accounts/test_native_passkeys_0120.py::test_native_sign_in_issues_an_attested_member_grant_verified_by_the_passkey", "tests/accounts/test_native_passkeys_0120.py::test_native_sign_in_refuses_an_assertion_made_for_another_origin"]},
    ),
    ("device-passkey-options", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_native_passkey_notice_refusal.py::test_rejected_native_passkey_does_not_queue_any_security_notice", "tests/accounts/test_native_passkeys_0120.py::test_native_passkeys_follow_the_platform_switch", "tests/accounts/test_native_passkeys_0120.py::test_native_sign_in_issues_an_attested_member_grant_verified_by_the_passkey"]},
    ),
    ("device-refresh", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_device_auth.py::test_browser_refresh_rejects_device_token_without_minting", "tests/accounts/test_device_auth.py::test_refresh_reuse_revokes_entire_device_grant", "tests/accounts/test_device_staff_grants.py::test_lost_role_revokes_the_grant_on_next_use"], "closed_or_archived": ["tests/accounts/test_reauth_proof_m1d.py::test_attested_device_proof_is_family_bound_and_revoked_on_deletion", "tests/accounts/test_refresh_generation.py::test_stale_generation_revokes_the_family_with_session_revoked"]},
        roles=["tests/accounts/test_device_staff_grants.py::test_lost_role_revokes_the_grant_on_next_use"],
    ),
    ("device-staff-grant", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_device_staff_grants.py::test_member_grant_steps_up_from_any_primary_method", "tests/accounts/test_device_staff_grants.py::test_step_up_refused_without_staff_role"]},
        roles=["tests/accounts/test_device_staff_grants.py::test_step_up_refused_without_staff_role"],
    ),
    ("member-account-profile", "PATCH"): E(
        "generic",
    ),
    ("member-account-session-detail", "DELETE"): E(
        "DeviceGrant",
        states={"active": ["tests/accounts/test_flow_member_session_device_states.py::test_revoking_a_device_session_twice_keeps_the_first_revocation_stamp", "tests/accounts/test_flow_member_session_device_states.py::test_unknown_malformed_and_foreign_session_ids_are_404_and_change_nothing"],
                "revoked": ["tests/accounts/test_flow_member_session_device_states.py::test_revoking_a_device_session_twice_keeps_the_first_revocation_stamp"]},
        roles=["tests/accounts/test_flow_member_session_device_states.py::test_session_revoke_is_404_when_the_switch_is_off_or_not_a_member_and_401_anonymous"],
        tenancy=["tests/accounts/test_flow_member_session_device_states.py::test_unknown_malformed_and_foreign_session_ids_are_404_and_change_nothing", "tests/accounts/test_flow_member_session_device_states.py::test_session_revoke_is_404_when_the_switch_is_off_or_not_a_member_and_401_anonymous"]),
    ("member-profile-photo", "DELETE"): E(
        "generic",
        states={"live": ["tests/accounts/test_join_d_profile_photo.py::test_replace_deletes_the_old_object_and_remove_deletes_the_row_and_bytes"]},
    ),
    ("member-profile-photo", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_join_d_profile_photo.py::test_presign_only_hands_out_the_staging_key_in_the_account_namespace"]},
    ),
    ("member-profile-photo", "PUT"): E(
        "generic",
        states={"live": ["tests/accounts/test_join_d_profile_photo.py::test_account_purge_erases_the_photo_and_the_export_names_it_without_the_key", "tests/accounts/test_join_d_profile_photo.py::test_finalize_needs_consent_strips_exif_and_stamps_the_row", "tests/accounts/test_join_d_profile_photo.py::test_replace_deletes_the_old_object_and_remove_deletes_the_row_and_bytes"]},
    ),
    ("member-saved-detail-detail", "DELETE"): E(
        "generic",
    ),
    ("member-saved-detail-detail", "PUT"): E(
        "generic",
    ),
    ("member-saved-details-export-create", "POST"): E(
        "generic",
        states={"live": ["tests/api_r2/test_person_credentials.py::test_token_reaches_own_account_reads_only_with_its_scope"]},
    ),
    ("member-saved-details-prefill", "POST"): E(
        "generic",
    ),
    ("member-saved-resume-complete", "POST"): E(
        "generic",
    ),
    ("member-saved-resume-create", "POST"): E(
        "generic",
    ),
    ("member-saved-resume-detail", "DELETE"): E(
        "generic",
    ),
    ("social-apple", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_apple_lifecycle_m1d.py::test_real_apple_signin_passes_code_and_redirect_but_exchange_failure_keeps_login_successful", "tests/accounts/test_native_config_m1a.py::test_native_apple_first_signin_passes_attested_app_id_as_single_audience", "tests/accounts/test_native_config_m1a.py::test_native_apple_rejects_app_ids_outside_the_native_allowlist"]},
    ),
    ("social-github-browser-callback", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/saved_details/test_foreign_census_cx9_wp4r3a.py::test_every_addressed_provider_method_has_identical_foreign_and_missing_refusals", "tests/accounts/saved_details/test_route_census_cx9_wp4r3a.py::test_every_provider_method_refuses_ineligible_identity_without_dml", "tests/accounts/test_claim_routes.py::test_callback_wrapper_and_catch_all_fail_the_guard"]},
        roles=["tests/events/programme/integration/test_g2a_admission_bridge.py::test_legacy_decisions_and_restore_cannot_bypass_application"],
        tenancy=["tests/accounts/saved_details/test_foreign_census_cx9_wp4r3a.py::test_every_addressed_provider_method_has_identical_foreign_and_missing_refusals"],
    ),
    ("social-github-browser-start", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_mfa_device.py::test_pending_mfa_revalidates_identity_and_live_account", "tests/accounts/test_account_restore_social_m1d.py::test_accounts_with_email_or_phone_must_use_their_recovery_channel", "tests/accounts/test_account_restore_social_m1d.py::test_fresh_linked_signin_restores_social_only_account_without_linking_or_sessions"], "closed_or_archived": ["tests/accounts/test_merge_proofs.py::test_resend_replaces_codes_and_cancel_ends_the_intent", "tests/bookings/test_booking_schedule_policy.py::test_dated_closed_day_refuses_create_and_approval", "tests/census/test_lock_watch_census_D07.py::test_waiter_behind_the_test_connection_is_cancelled_and_reported"]},
        roles=["tests/accounts/test_account_restore_social_m1d.py::test_no_second_factor_means_missing_stale_or_invalid_provider_auth_time_cannot_restore", "tests/accounts/test_native_github_0120.py::test_existing_grant_state_cannot_be_finished_by_another_device", "tests/accounts/test_oidc_browser_protocol_p7.py::test_successful_state_cannot_be_replayed"],
        tenancy=["tests/backup/test_station_credentials_restore.py::test_a_per_space_revocation_leaves_other_spaces_working", "tests/comp4/test_membership_freeze.py::test_refusals_403_404_and_switch_off", "tests/events/test_staff_grant_oidc_browser.py::test_staff_oidc_refuses_disabled_tenant_and_inactive_account"],
    ),
    ("social-github-device", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_hosted_idp_exchange.py::test_a_disabled_provider_and_the_social_switch_are_refused_before_the_nonce_burns", "tests/accounts/test_hosted_idp_exchange.py::test_a_firebase_token_signs_a_member_in_and_keeps_its_verified_email", "tests/accounts/test_hosted_idp_exchange.py::test_a_missing_or_burned_nonce_is_refused"], "closed_or_archived": ["tests/accounts/test_hosted_idp_exchange.py::test_a_restricted_or_retired_account_is_refused", "tests/accounts/test_oidc_provider_failures.py::test_invalid_grant_or_token_is_rejected_and_closed", "tests/accounts/test_oidc_provider_failures.py::test_unavailable_token_endpoint_is_sanitized_and_closed"]},
        roles=["tests/accounts/test_native_github_0120.py::test_existing_grant_state_cannot_be_finished_by_another_device", "tests/accounts/test_security_review_hosted_idp.py::test_es256_signature_malleability_cannot_replay_a_spent_token", "tests/accounts/test_security_review_hosted_idp.py::test_firebase_needs_auth_time_and_refuses_anonymous_and_wrong_project"],
    ),
    ("social-github-device-start", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_mfa_device.py::test_pending_mfa_revalidates_identity_and_live_account", "tests/accounts/test_account_restore_social_m1d.py::test_accounts_with_email_or_phone_must_use_their_recovery_channel", "tests/accounts/test_account_restore_social_m1d.py::test_fresh_linked_signin_restores_social_only_account_without_linking_or_sessions"], "closed_or_archived": ["tests/accounts/test_merge_proofs.py::test_resend_replaces_codes_and_cancel_ends_the_intent", "tests/bookings/test_booking_schedule_policy.py::test_dated_closed_day_refuses_create_and_approval", "tests/census/test_lock_watch_census_D07.py::test_waiter_behind_the_test_connection_is_cancelled_and_reported"]},
        roles=["tests/accounts/test_account_restore_social_m1d.py::test_no_second_factor_means_missing_stale_or_invalid_provider_auth_time_cannot_restore", "tests/accounts/test_native_github_0120.py::test_existing_grant_state_cannot_be_finished_by_another_device", "tests/accounts/test_oidc_browser_protocol_p7.py::test_successful_state_cannot_be_replayed"],
        tenancy=["tests/backup/test_station_credentials_restore.py::test_a_per_space_revocation_leaves_other_spaces_working", "tests/comp4/test_membership_freeze.py::test_refusals_403_404_and_switch_off", "tests/events/test_staff_grant_oidc_browser.py::test_staff_oidc_refuses_disabled_tenant_and_inactive_account"],
    ),
    ("social-github-link-start", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_mfa_device.py::test_pending_mfa_revalidates_identity_and_live_account", "tests/accounts/test_account_restore_social_m1d.py::test_accounts_with_email_or_phone_must_use_their_recovery_channel", "tests/accounts/test_account_restore_social_m1d.py::test_fresh_linked_signin_restores_social_only_account_without_linking_or_sessions"], "closed_or_archived": ["tests/accounts/test_merge_proofs.py::test_resend_replaces_codes_and_cancel_ends_the_intent", "tests/bookings/test_booking_schedule_policy.py::test_dated_closed_day_refuses_create_and_approval", "tests/census/test_lock_watch_census_D07.py::test_waiter_behind_the_test_connection_is_cancelled_and_reported"]},
        roles=["tests/accounts/test_account_restore_social_m1d.py::test_no_second_factor_means_missing_stale_or_invalid_provider_auth_time_cannot_restore", "tests/accounts/test_native_github_0120.py::test_existing_grant_state_cannot_be_finished_by_another_device", "tests/accounts/test_oidc_browser_protocol_p7.py::test_successful_state_cannot_be_replayed"],
        tenancy=["tests/backup/test_station_credentials_restore.py::test_a_per_space_revocation_leaves_other_spaces_working", "tests/comp4/test_membership_freeze.py::test_refusals_403_404_and_switch_off", "tests/events/test_staff_grant_oidc_browser.py::test_staff_oidc_refuses_disabled_tenant_and_inactive_account"],
    ),
    ("social-google", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_contexts.py::test_each_cookie_rotates_and_logout_leaves_other_contexts_alive", "tests/account_split/test_p2_contexts.py::test_login_resolves_same_email_only_in_selected_namespace", "tests/account_split/test_p2_contexts.py::test_staff_login_requires_slug_and_refuses_foreign_username"]},
        roles=["tests/accounts/test_login_risk.py::test_a_space_cannot_loosen_the_platform_check", "tests/accounts/test_person_login.py::test_converted_staff_signs_in_with_username_and_sees_staff_roles", "tests/accounts/test_person_login.py::test_held_email_cannot_sign_in_but_username_can"],
        tenancy=["tests/account_split/test_p2_contexts.py::test_staff_login_requires_slug_and_refuses_foreign_username", "tests/account_split/test_p2_contexts.py::test_wrong_cookie_kind_or_tenant_is_never_consumed"],
    ),
    ("social-hosted-exchange", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_hosted_idp_exchange.py::test_a_disabled_provider_and_the_social_switch_are_refused_before_the_nonce_burns", "tests/accounts/test_hosted_idp_exchange.py::test_a_firebase_token_signs_a_member_in_and_keeps_its_verified_email", "tests/accounts/test_hosted_idp_exchange.py::test_a_generic_oidc_slug_is_not_a_hosted_exchange"], "closed_or_archived": ["tests/accounts/test_hosted_idp_exchange.py::test_a_restricted_or_retired_account_is_refused", "tests/accounts/test_oidc_provider_failures.py::test_invalid_grant_or_token_is_rejected_and_closed", "tests/accounts/test_oidc_provider_failures.py::test_unavailable_token_endpoint_is_sanitized_and_closed"]},
        roles=["tests/accounts/test_native_github_0120.py::test_existing_grant_state_cannot_be_finished_by_another_device", "tests/accounts/test_security_review_hosted_idp.py::test_es256_signature_malleability_cannot_replay_a_spent_token", "tests/accounts/test_security_review_hosted_idp.py::test_firebase_needs_auth_time_and_refuses_anonymous_and_wrong_project"],
    ),
    ("social-hosted-link", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_hosted_idp_config.py::test_a_signed_in_member_links_a_hosted_identity_and_is_never_signed_in", "tests/accounts/test_hosted_idp_config.py::test_linking_needs_a_browser_session"]},
    ),
    ("social-link-callback", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_clerk_harden.py::test_verified_clerk_email_does_not_sign_in_as_the_account_when_auto_link_is_off", "tests/accounts/test_clerk_signin.py::test_full_flow_pkce_state_nonce_secret_session_and_audit", "tests/accounts/test_clerk_signin.py::test_token_endpoint_and_jwks_outage_are_503"], "closed_or_archived": ["tests/events/programme/integration/test_g2a_cohort_lifecycle.py::test_staff_reopen_archives_answers_and_retains_registration_and_debt"]},
        roles=["tests/accounts/test_social_link_browser.py::test_another_session_cannot_finish_the_link", "tests/accounts/test_social_link_browser.py::test_link_attempt_cannot_sign_in_and_sign_in_attempt_cannot_link", "tests/cloud/verification/test_harness.py::HarnessTests::test_an_incomplete_gate_cannot_finish_green"],
        tenancy=["tests/events/test_staff_grant_oidc_browser.py::test_staff_oidc_refuses_disabled_tenant_and_inactive_account", "tests/tenant_migration/test_booking_decision_import.py::test_purged_mapped_creator_is_unavailable_not_rebound_to_live_replay", "tests/tenant_migration/test_booking_decision_import.py::test_unretained_booking_stays_unavailable_even_after_identifier_reappears"],
    ),
    ("social-nonce", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_apple_lifecycle_m1d.py::test_real_apple_signin_passes_code_and_redirect_but_exchange_failure_keeps_login_successful", "tests/accounts/test_attestation_dispatch_m1a.py::test_social_attestation_outage_returns_503_instead_of_restart", "tests/accounts/test_doors_require_mfa.py::test_google_and_apple_web_challenge_staff_then_verify"]},
        roles=["tests/accounts/test_social_auth.py::test_member_surface_token_cannot_call_staff_api_without_origin", "tests/accounts/test_social_first_grant.py::test_spent_challenge_cannot_back_nonce", "tests/accounts/test_social_first_grant.py::test_unapproved_registration_cannot_back_nonce"],
        tenancy=["tests/accounts/test_native_settings_mfa_link.py::test_device_link_rejects_foreign_web_and_wrong_platform_nonces", "tests/accounts/test_social_auth.py::test_unconfigured_social_auth_is_hidden_and_provider_route_is_404"],
    ),
    ("social-oidc", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_oidc_social_login_route.py::test_a_missing_body_is_a_typed_400_not_a_500", "tests/accounts/test_oidc_social_login_route.py::test_a_verified_token_signs_the_member_in_through_the_slug_route", "tests/accounts/test_oidc_social_login_route.py::test_an_invalid_surface_is_a_400_naming_the_field"]},
        tenancy=["tests/accounts/test_oidc_social_login_route.py::test_an_unconfigured_provider_is_the_typed_404_social_unavailable"],
    ),
    ("social-oidc-browser-callback", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/saved_details/test_foreign_census_cx9_wp4r3a.py::test_every_addressed_provider_method_has_identical_foreign_and_missing_refusals", "tests/accounts/saved_details/test_route_census_cx9_wp4r3a.py::test_every_provider_method_refuses_ineligible_identity_without_dml", "tests/accounts/test_claim_routes.py::test_callback_wrapper_and_catch_all_fail_the_guard"], "closed_or_archived": ["tests/events/programme/integration/test_g2a_cohort_lifecycle.py::test_staff_reopen_archives_answers_and_retains_registration_and_debt"]},
        roles=["tests/accounts/test_oidc_browser_protocol_p7.py::test_successful_state_cannot_be_replayed", "tests/accounts/test_social_link_browser.py::test_another_session_cannot_finish_the_link", "tests/accounts/test_social_link_browser.py::test_link_attempt_cannot_sign_in_and_sign_in_attempt_cannot_link"],
        tenancy=["tests/accounts/saved_details/test_foreign_census_cx9_wp4r3a.py::test_every_addressed_provider_method_has_identical_foreign_and_missing_refusals", "tests/events/test_staff_grant_oidc_browser.py::test_staff_oidc_refuses_disabled_tenant_and_inactive_account", "tests/tenant_migration/test_booking_decision_import.py::test_purged_mapped_creator_is_unavailable_not_rebound_to_live_replay"],
    ),
    ("social-oidc-browser-start", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_mfa_device.py::test_pending_mfa_revalidates_identity_and_live_account", "tests/accounts/test_account_restore_social_m1d.py::test_accounts_with_email_or_phone_must_use_their_recovery_channel", "tests/accounts/test_account_restore_social_m1d.py::test_fresh_linked_signin_restores_social_only_account_without_linking_or_sessions"], "closed_or_archived": ["tests/accounts/test_merge_proofs.py::test_resend_replaces_codes_and_cancel_ends_the_intent", "tests/bookings/test_booking_schedule_policy.py::test_dated_closed_day_refuses_create_and_approval", "tests/census/test_lock_watch_census_D07.py::test_waiter_behind_the_test_connection_is_cancelled_and_reported"]},
        roles=["tests/accounts/test_account_restore_social_m1d.py::test_no_second_factor_means_missing_stale_or_invalid_provider_auth_time_cannot_restore", "tests/accounts/test_clerk_signin.py::test_discovery_cannot_move_the_keys_or_the_secret_bearing_endpoint", "tests/accounts/test_native_github_0120.py::test_existing_grant_state_cannot_be_finished_by_another_device"],
        tenancy=["tests/backup/test_station_credentials_restore.py::test_a_per_space_revocation_leaves_other_spaces_working", "tests/comp4/test_membership_freeze.py::test_refusals_403_404_and_switch_off", "tests/events/test_staff_grant_oidc_browser.py::test_staff_oidc_refuses_disabled_tenant_and_inactive_account"],
    ),
    ("social-oidc-link-start", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_social_link_browser.py::test_unknown_oidc_provider_is_404"]},
        tenancy=["tests/accounts/test_social_link_browser.py::test_unknown_oidc_provider_is_404"],
    ),
    ("social-provider-detail", "DELETE"): E(
        "generic",
        states={"live": ["tests/accounts/test_oidc_unlink.py::test_an_oidc_identity_with_a_password_behind_it_can_be_unlinked", "tests/accounts/test_oidc_unlink.py::test_the_last_credential_guard_still_applies_to_oidc", "tests/accounts/test_oidc_unlink.py::test_unknown_or_unlinked_providers_are_still_404"]},
        tenancy=["tests/accounts/test_oidc_unlink.py::test_unknown_or_unlinked_providers_are_still_404", "tests/organizations/test_flow_member_link_states.py::test_a_link_that_does_not_exist_for_this_pair_is_404_and_leaves_the_real_link_alone"],
    ),
    ("social-providers", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_doors_require_mfa.py::test_github_challenges_staff", "tests/accounts/test_github_auth.py::test_existing_verified_account_linking_and_mfa_skip", "tests/accounts/test_github_auth.py::test_github_only_lockout_form_and_api"], "closed_or_archived": ["tests/events/test_event_conflicts_machines_equipment.py::test_machine_repair_after_linking_is_a_conflict_and_nothing_is_cancelled", "tests/events/test_event_workshop_machines.py::test_cancelled_machine_booking_is_replaced_and_the_link_keeps_the_original", "tests/legacy_worktree_imports/organizations/test_org_authority.py::test_archived_linked_space_excludes_org_authority"]},
        roles=["tests/operations/test_org_report_scope.py::test_grant_from_a_different_organization_is_denied", "tests/operations/test_org_report_scope.py::test_inactive_organization_is_denied", "tests/operations/test_org_report_scope.py::test_local_makerspace_action_without_organization_grant_is_denied"],
        tenancy=["tests/accounts/test_native_settings_mfa_link.py::test_device_link_rejects_foreign_web_and_wrong_platform_nonces", "tests/events/test_event_workshop_machines.py::test_cross_tenant_staff_and_bookings_are_refused", "tests/machines/test_certification_ui_api.py::test_policy_is_tenant_local_and_requires_space_manager_identity"],
    ),
}


# GAP-MEMBER2 promotion of its seeded routes (decisions 1150, 1172).
from .member_gap_gmem import apply as _apply_gmem  # noqa: E402

_apply_gmem(EDIT_FLOW_MATRIX)
