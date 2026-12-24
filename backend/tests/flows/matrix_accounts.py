"""Edit-flow registry for the `accounts` module (part 1/2) (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("accounts_nativeappregistration_mobile_readiness", "*"): E(
        "generic",
    ),
    ("accounts_user_pii_reveal", "*"): E(
        "generic",
        states={"live": ["tests/accounts/test_pii_presentation.py::test_control_reveal_page_needs_a_reason_and_records_it"]},
    ),
    ("admin-makerspace-pii-access", "DELETE"): E(
        "generic",
    ),
    ("admin-makerspace-pii-access", "POST"): E(
        "generic",
    ),
    ("admin-platform-ip-block-unblock", "POST"): E(
        "generic",
    ),
    ("admin-platform-ip-rule", "DELETE"): E(
        "generic",
    ),
    ("admin-platform-ip-rule", "PATCH"): E(
        "generic",
    ),
    ("admin-platform-ip-rules", "POST"): E(
        "generic",
    ),
    ("admin-platform-native-app", "PATCH"): E(
        "generic",
    ),
    ("admin-platform-native-apps", "POST"): E(
        "generic",
        states={"live": ["tests/r2_parity_followups_local/test_native_apps.py::test_register_approve_and_revoke_through_the_control_form", "tests/r2_parity_followups_local/test_native_apps.py::test_the_control_validation_applies"]},
    ),
    ("admin-platform-oidc-provider", "PATCH"): E(
        "generic",
        states={"live": ["tests/accounts/test_clerk_config.py::test_console_creates_a_clerk_provider_with_a_write_only_encrypted_secret"]},
    ),
    ("admin-platform-oidc-providers", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_clerk_config.py::test_console_creates_a_clerk_provider_with_a_write_only_encrypted_secret", "tests/accounts/test_clerk_config.py::test_console_rejects_a_bad_frontend_api_url", "tests/accounts/test_clerk_harden.py::test_console_and_admin_create_clerk_with_auto_link_off_unless_turned_on"]},
    ),
    ("auth-account-deletion", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_account_deletion.py::test_deletion_endpoint_confirmation_openapi_shape_and_cookie_clearing", "tests/accounts/test_account_deletion.py::test_locked_blocker_response_preserves_integer_counts", "tests/accounts/test_reauth_proof_m1d.py::test_existing_recent_auth_helper_can_authorize_member_surface_without_staff_membership"], "closed_or_archived": ["tests/accounts/test_reauth_proof_m1d.py::test_attested_device_proof_is_family_bound_and_revoked_on_deletion"]},
    ),
    ("auth-account-merge-passkey-options", "POST"): E(
        "generic",
    ),
    ("auth-account-merge-start", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_mfa_device.py::test_pending_mfa_revalidates_identity_and_live_account", "tests/accounts/test_account_restore_social_m1d.py::test_accounts_with_email_or_phone_must_use_their_recovery_channel", "tests/accounts/test_account_restore_social_m1d.py::test_fresh_linked_signin_restores_social_only_account_without_linking_or_sessions"], "closed_or_archived": ["tests/accounts/test_merge_proofs.py::test_resend_replaces_codes_and_cancel_ends_the_intent", "tests/bookings/test_booking_schedule_policy.py::test_dated_closed_day_refuses_create_and_approval", "tests/census/test_lock_watch_census_D07.py::test_waiter_behind_the_test_connection_is_cancelled_and_reported"]},
        roles=["tests/accounts/test_account_restore_social_m1d.py::test_no_second_factor_means_missing_stale_or_invalid_provider_auth_time_cannot_restore", "tests/accounts/test_native_github_0120.py::test_existing_grant_state_cannot_be_finished_by_another_device", "tests/accounts/test_oidc_browser_protocol_p7.py::test_successful_state_cannot_be_replayed"],
        tenancy=["tests/backup/test_station_credentials_restore.py::test_a_per_space_revocation_leaves_other_spaces_working", "tests/comp4/test_membership_freeze.py::test_refusals_403_404_and_switch_off", "tests/events/test_staff_grant_oidc_browser.py::test_staff_oidc_refuses_disabled_tenant_and_inactive_account"],
    ),
    ("auth-account-restore-email", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_account_restore_m1d.py::test_restore_requires_new_password_is_single_use_and_audited"]},
    ),
    ("auth-account-restore-phone", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_account_restore_delivery_m1d.py::test_phone_restore_requires_new_password_and_never_mints_a_session"]},
    ),
    ("auth-account-restore-social-complete", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_account_restore_native_m1d.py::test_native_only_linked_provider_restore_requires_exact_app_and_fresh_token"]},
    ),
    ("auth-account-restore-social-start", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_account_restore_native_m1d.py::test_native_only_linked_provider_restore_requires_exact_app_and_fresh_token"]},
    ),
    ("auth-change-password", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p4_retirement.py::test_purge_retires_nobody_and_keeps_global_auth_audits_and_attestation", "tests/account_split/test_p6_acceptance_gaps.py::test_staff_http_onboarding_and_first_password_change_with_optional_modules_off", "tests/accounts/test_password_breach.py::test_change_password_refuses_a_breached_password"], "closed_or_archived": ["tests/legacy_worktree_imports/account_split/test_p4_backup_shells.py::test_full_archive_readable_main_scrubs_staff_but_keeps_signed_auth_actor"]},
        roles=["tests/test_module_program_security_p11.py::test_a_walk_in_cannot_reach_the_change_password_endpoint"],
    ),
    ("auth-claim-redeem", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_claim_acceptance_p7.py::test_claim_cannot_submit_machine_service_but_can_read_activity", "tests/accounts/test_claim_acceptance_p7.py::test_claim_completes_all_three_public_self_checkout_surfaces", "tests/accounts/test_claim_acceptance_p7.py::test_claim_creates_a_public_booking"], "closed_or_archived": ["tests/accounts/test_walk_in_claim_gaps.py::test_a_code_issued_before_the_membership_was_revoked_cannot_be_redeemed", "tests/accounts/test_walk_in_claim_gaps.py::test_a_live_claim_session_ends_when_the_membership_is_revoked"]},
        roles=["tests/accounts/test_claim_acceptance_p7.py::test_claim_cannot_submit_machine_service_but_can_read_activity", "tests/accounts/test_claim_session_contract_p7.py::test_claim_session_cannot_accept_a_waiver", "tests/accounts/test_claim_session_contract_p7.py::test_every_refused_matrix_entry_returns_403"],
        tenancy=["tests/accounts/test_claim_session_contract_p7.py::test_claim_document_metadata_excludes_foreign_host_receipts", "tests/accounts/test_claim_session_contract_p7.py::test_mixed_ownership_reads_and_checkout_never_return_a_foreign_row", "tests/accounts/test_walk_in_claim_gaps.py::test_a_code_redeemed_at_another_makerspace_is_refused"],
    ),
    ("auth-device-detail", "DELETE"): E(
        "DeviceGrant",
        states={"active": ["tests/accounts/test_flow_member_session_device_states.py::test_forgetting_a_remembered_device_is_204_once_then_404_and_keeps_the_first_stamp"], "revoked": ["tests/accounts/test_flow_member_session_device_states.py::test_forgetting_a_remembered_device_is_204_once_then_404_and_keeps_the_first_stamp"]},
        roles=["tests/accounts/test_flow_member_session_device_states.py::test_forgetting_a_foreign_device_is_404_and_anonymous_is_401_and_nothing_changes"],
        tenancy=["tests/accounts/test_flow_member_session_device_states.py::test_forgetting_a_foreign_device_is_404_and_anonymous_is_401_and_nothing_changes"]),
    ("auth-email-verification-confirm", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_account_restore_apple_m1d.py::test_multiple_departures_keep_each_apple_token_snapshot_separate", "tests/accounts/test_account_restore_apple_m1d.py::test_revocation_retry_after_restore_is_bound_to_its_original_deadline", "tests/accounts/test_account_restore_apple_m1d.py::test_stage_a_captures_encrypted_token_and_version_then_worker_revokes_only_old_token"], "closed_or_archived": ["tests/accounts/test_account_restore_m1d.py::test_restoration_keeps_memberships_device_grants_sessions_and_push_revoked", "tests/accounts/test_account_restore_m1d.py::test_restore_cancels_unrun_purge_work_and_task_skips_restored_user"]},
        roles=["tests/accounts/test_reauth_proof_m1d.py::test_enrollment_email_link_cannot_authorize_deletion"],
        tenancy=["tests/accounts/test_member_registration_m1.py::test_confirm_expiry_attempt_limit_and_foreign_safety", "tests/accounts/test_member_registration_m1.py::test_managed_otp_quota_and_response_leak_sweep"],
    ),
    ("auth-email-verification-resend", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_member_registration_m1.py::test_managed_otp_quota_and_response_leak_sweep", "tests/accounts/test_member_registration_m1.py::test_resend_cooldown_and_login_by_email_or_username", "tests/accounts/test_password_login_surfaces_p3ii.py::test_unverified_signup_session_is_verification_only_then_becomes_member"]},
        tenancy=["tests/accounts/test_member_registration_m1.py::test_managed_otp_quota_and_response_leak_sweep"],
    ),
    ("auth-forgot-password", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_password_reset.py::test_nonmember_requests_are_generic_without_a_queue_row_or_mail", "tests/accounts/test_password_reset_endpoints.py::test_all_otp_failures_are_byte_identical_and_unknown_has_no_envelope", "tests/accounts/test_password_reset_endpoints.py::test_request_cooldown_is_a_generic_acknowledgement_not_an_oracle"], "closed_or_archived": ["tests/accounts/test_account_restore_delivery_m1d.py::test_reset_request_active_archived_unknown_has_same_acknowledgement_without_delivery", "tests/accounts/test_password_reset_endpoints.py::test_request_api_fails_closed_before_validation_when_mail_is_unconfigured"]},
        roles=["tests/test_module_program_security_p11.py::test_a_walk_in_cannot_be_turned_into_an_account_by_forgot_password"],
    ),
    ("auth-login", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_contexts.py::test_browser_password_refusal_keeps_axes_failure_accounting", "tests/account_split/test_p2_contexts.py::test_custom_origin_must_match_staff_makerspace_and_platform_origin", "tests/account_split/test_p2_contexts.py::test_each_cookie_rotates_and_logout_leaves_other_contexts_alive"], "closed_or_archived": ["tests/accounts/saved_details/test_event_erasure_hooks.py::test_erased_fence_cannot_be_deleted_and_recreated_while_user_exists", "tests/accounts/test_ip_autoblock.py::test_a_revoked_or_unsigned_device_does_not_bypass", "tests/accounts/test_ip_autoblock.py::test_expired_blocks_and_unflagged_routes_are_never_refused"]},
        roles=["tests/account_split/test_p2_mfa_device.py::test_native_old_password_cannot_pass_a_concurrent_reset", "tests/accounts/saved_details/test_event_erasure_hooks.py::test_erased_fence_cannot_be_deleted_and_recreated_while_user_exists", "tests/accounts/test_capability_last_known_good_p3b.py::test_successful_login_methods_read_caches_boolean_values_without_writing"],
        tenancy=["tests/account_split/test_p2_contexts.py::test_staff_login_requires_slug_and_refuses_foreign_username", "tests/account_split/test_p2_contexts.py::test_wrong_cookie_kind_or_tenant_is_never_consumed", "tests/accounts/test_member_registration_m1.py::test_managed_otp_quota_and_response_leak_sweep"],
    ),
    ("auth-login-code-resend", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_login_risk.py::test_resend_replaces_the_code_at_most_twice"]},
    ),
    ("auth-logout", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_contexts.py::test_each_cookie_rotates_and_logout_leaves_other_contexts_alive", "tests/accounts/test_session_cookies.py::test_logout_expires_legacy_staff_cookies", "tests/stage4/test_s4c_logout.py::test_default_context_does_not_select_the_platform_cookie"]},
        roles=["tests/stage4/test_s4c_logout.py::test_invalid_context_cannot_choose_a_cookie_to_clear"],
    ),
    ("auth-logout-all", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_logout_all_m1g.py::test_logout_all_requires_authentication", "tests/accounts/test_logout_all_m1g.py::test_logout_all_revokes_every_credential_and_push", "tests/accounts/test_logout_all_m1g.py::test_logout_all_rolls_back_when_audit_fails"]},
    ),
    ("auth-me", "PATCH"): E(
        "generic",
        states={"live": ["tests/i18n/test_locale_api.py::test_me_get_and_patch_round_trip_with_one_audit_row", "tests/i18n/test_locale_api.py::test_me_patch_refuses_bad_bodies", "tests/i18n/test_locale_api.py::test_me_patch_requires_authentication"]},
    ),
    ("auth-member-sign-up", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p6_acceptance_gaps.py::test_http_member_signup_with_staff_email_keeps_credentials_and_verification_separate", "tests/accounts/test_account_restore_delivery_m1d.py::test_signup_is_unchanged_and_does_not_send_restore_mail", "tests/accounts/test_login_methods_p10.py::test_self_registration_is_refused_generically_when_off"], "closed_or_archived": ["tests/events/test_organization_audience_projections.py::test_own_ticket_png_qr_calendar_and_cancel_survive_membership_and_organizer_loss", "tests/events/test_ticket_types.py::test_idempotent_registration_retry_survives_closed_ticket_sales", "tests/events/test_ticketing_review_regressions.py::test_revoked_membership_hides_and_refuses_member_prices"]},
        roles=["tests/events/test_organization_audience_admission.py::test_optional_invites_cannot_substitute_for_membership_or_consume_on_failed_admission", "tests/events/test_registration_audience.py::test_accounts_registration_cannot_bypass_account_standing", "tests/events/test_registration_audience.py::test_contact_fallback_cannot_replace_account_identity_or_bind_an_invite"],
        tenancy=["tests/accounts/test_member_registration_m1.py::test_managed_otp_quota_and_response_leak_sweep", "tests/events/test_event_invites.py::test_bad_invites_have_uniform_404_and_do_not_register", "tests/l21a_local/test_crew_withdraw_route_mod2.py::test_withdraw_twice_is_a_404_and_does_not_add_audit_rows"],
    ),
    ("auth-mfa", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_account_deletion.py::test_stage_a_revokes_native_families_and_account_only_push_destinations", "tests/accounts/test_account_restore_apple_m1d.py::test_multiple_departures_keep_each_apple_token_snapshot_separate", "tests/accounts/test_device_staff_grants.py::test_member_grant_steps_up_from_any_primary_method"], "closed_or_archived": ["tests/accounts/test_reauthentication.py::test_all_proof_bindings_fail_closed"]},
        roles=["tests/accounts/test_reauthentication.py::test_completed_social_without_mfa_cannot_extend_auth_time_with_empty_post", "tests/accounts/test_reauthentication.py::test_link_unlink_changes_credential_version_and_cannot_resurrect_proof", "tests/accounts/test_reauthentication_boundaries.py::test_recent_proof_never_expands_cross_tenant_role_authority"],
        tenancy=["tests/accounts/test_device_staff_grants.py::test_password_staff_login_needs_mfa_and_issues_fixed_tenant_grant", "tests/accounts/test_mfa_enforcement.py::test_global_mfa_enrollment_remains_available_when_staff_tenant_is_frozen", "tests/accounts/test_reauthentication_boundaries.py::test_recent_proof_never_expands_cross_tenant_role_authority"],
    ),
    ("auth-mfa-confirm", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_mfa_enforcement.py::test_global_mfa_enrollment_remains_available_when_staff_tenant_is_frozen", "tests/accounts/test_mfa_workflows.py::test_superadmin_enrollment_encrypts_secret_and_shows_ten_codes_once", "tests/accounts/test_native_settings_mfa_link.py::test_member_enrolls_authenticator_on_the_same_device_grant"], "closed_or_archived": ["tests/tenant_migration/test_source_gate.py::test_login_and_refresh_remain_available_while_one_tenant_is_closed"]},
        tenancy=["tests/accounts/test_mfa_enforcement.py::test_global_mfa_enrollment_remains_available_when_staff_tenant_is_frozen", "tests/tenant_migration/test_source_gate.py::test_login_and_refresh_remain_available_while_one_tenant_is_closed"],
    ),
    ("auth-mfa-enroll", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_mfa_challenge_purpose.py::test_a_risk_code_never_enrols", "tests/accounts/test_mfa_enforcement.py::test_global_mfa_enrollment_remains_available_when_staff_tenant_is_frozen", "tests/accounts/test_mfa_workflows.py::test_superadmin_enrollment_encrypts_secret_and_shows_ten_codes_once"], "closed_or_archived": ["tests/tenant_migration/test_source_gate.py::test_login_and_refresh_remain_available_while_one_tenant_is_closed"]},
        tenancy=["tests/accounts/test_mfa_enforcement.py::test_global_mfa_enrollment_remains_available_when_staff_tenant_is_frozen", "tests/tenant_migration/test_source_gate.py::test_login_and_refresh_remain_available_while_one_tenant_is_closed"],
    ),
    ("auth-mfa-passkey-options", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_native_passkeys_0120.py::test_native_second_factor_refuses_an_assertion_for_another_origin", "tests/accounts/test_native_passkeys_0120.py::test_passkey_is_the_second_factor_of_a_native_password_sign_in", "tests/accounts/test_passkey_rp_id.py::test_second_factor_options_and_verify_helper"]},
    ),
    ("auth-mfa-verify", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_mfa_device.py::test_mfa_completion_keeps_first_factor_kind_and_context_cookie", "tests/account_split/test_p2_mfa_device.py::test_pending_mfa_revalidates_identity_and_live_account", "tests/accounts/test_account_deletion.py::test_stage_a_revokes_native_families_and_account_only_push_destinations"], "closed_or_archived": ["tests/accounts/test_reauthentication.py::test_all_proof_bindings_fail_closed"]},
        roles=["tests/accounts/test_flow_member_device_grant_states.py::test_active_event_role_steps_up_to_an_event_grant_limited_to_that_event", "tests/accounts/test_mfa_concurrency.py::test_concurrent_challenges_cannot_consume_the_same_totp_step", "tests/accounts/test_mfa_enforcement.py::test_control_challenge_cannot_be_consumed_on_api"],
        tenancy=["tests/accounts/test_device_staff_grants.py::test_password_staff_login_needs_mfa_and_issues_fixed_tenant_grant", "tests/accounts/test_reauthentication_boundaries.py::test_recent_proof_never_expands_cross_tenant_role_authority", "tests/accounts/test_reauthentication_membership_routes.py::test_recent_proof_does_not_expand_membership_tenant_scope"],
    ),
    ("auth-reauth", "POST"): E(
        "ReauthProof",
        states={"none": ["tests/accounts/test_flow_member_reauth_cells.py::test_password_step_up_in_each_proof_state"], "fresh": ["tests/accounts/test_flow_member_reauth_cells.py::test_password_step_up_in_each_proof_state"],
                "expired": ["tests/accounts/test_flow_member_reauth_cells.py::test_password_step_up_in_each_proof_state"]},
        roles=["tests/accounts/test_flow_member_reauth_cells.py::test_anonymous_is_401_and_stamps_no_proof"],
        na={"tenancy": "The proof is the caller's own session row; there is no foreign id."}),
    ("auth-reauth-enrollment-confirm", "POST"): E(
        "ReauthProof",
        states={"none": ["tests/accounts/test_flow_member_reauth_cells.py::test_a_bad_body_is_refused_with_4xx_and_stamps_no_proof"]},
        roles=["tests/accounts/test_flow_member_reauth_cells.py::test_anonymous_is_401_and_stamps_no_proof"],
        na={"fresh": "A fresh proof does not change this provider step; it only mints or refreshes the stamp.",
            "expired": "An expired proof does not change this provider step; it only mints or refreshes the stamp.",
            "tenancy": "The proof is the caller's own session row; there is no foreign id."}),
    ("auth-reauth-enrollment-email", "POST"): E(
        "ReauthProof",
        states={"none": ["tests/accounts/test_flow_member_reauth_cells.py::test_a_bad_body_is_refused_with_4xx_and_stamps_no_proof"]},
        roles=["tests/accounts/test_flow_member_reauth_cells.py::test_anonymous_is_401_and_stamps_no_proof"],
        na={"fresh": "A fresh proof does not change this provider step; it only mints or refreshes the stamp.",
            "expired": "An expired proof does not change this provider step; it only mints or refreshes the stamp.",
            "tenancy": "The proof is the caller's own session row; there is no foreign id."}),
    ("auth-reauth-passkey", "POST"): E(
        "ReauthProof",
        states={"none": ["tests/accounts/test_flow_member_reauth_cells.py::test_a_bad_body_is_refused_with_4xx_and_stamps_no_proof"]},
        roles=["tests/accounts/test_flow_member_reauth_cells.py::test_anonymous_is_401_and_stamps_no_proof"],
        na={"fresh": "A fresh proof does not change this provider step; it only mints or refreshes the stamp.",
            "expired": "An expired proof does not change this provider step; it only mints or refreshes the stamp.",
            "tenancy": "The proof is the caller's own session row; there is no foreign id."}),
    ("auth-reauth-passkey-options", "POST"): E(
        "ReauthProof",
        states={"none": ["tests/accounts/test_flow_member_reauth_cells.py::test_a_bad_body_is_refused_with_4xx_and_stamps_no_proof"]},
        roles=["tests/accounts/test_flow_member_reauth_cells.py::test_anonymous_is_401_and_stamps_no_proof"],
        na={"fresh": "A fresh proof does not change this provider step; it only mints or refreshes the stamp.",
            "expired": "An expired proof does not change this provider step; it only mints or refreshes the stamp.",
            "tenancy": "The proof is the caller's own session row; there is no foreign id."}),
    ("auth-reauth-phone-confirm", "POST"): E(
        "ReauthProof",
        states={"none": ["tests/accounts/test_flow_member_reauth_cells.py::test_a_bad_body_is_refused_with_4xx_and_stamps_no_proof"]},
        roles=["tests/accounts/test_flow_member_reauth_cells.py::test_anonymous_is_401_and_stamps_no_proof"],
        na={"fresh": "A fresh proof does not change this provider step; it only mints or refreshes the stamp.",
            "expired": "An expired proof does not change this provider step; it only mints or refreshes the stamp.",
            "tenancy": "The proof is the caller's own session row; there is no foreign id."}),
    ("auth-reauth-phone-start", "POST"): E(
        "ReauthProof",
        states={"none": ["tests/accounts/test_flow_member_reauth_cells.py::test_a_bad_body_is_refused_with_4xx_and_stamps_no_proof"]},
        roles=["tests/accounts/test_flow_member_reauth_cells.py::test_anonymous_is_401_and_stamps_no_proof"],
        na={"fresh": "A fresh proof does not change this provider step; it only mints or refreshes the stamp.",
            "expired": "An expired proof does not change this provider step; it only mints or refreshes the stamp.",
            "tenancy": "The proof is the caller's own session row; there is no foreign id."}),
    ("auth-reauth-social-complete", "POST"): E(
        "ReauthProof",
        states={"none": ["tests/accounts/test_flow_member_reauth_cells.py::test_a_bad_body_is_refused_with_4xx_and_stamps_no_proof"]},
        roles=["tests/accounts/test_flow_member_reauth_cells.py::test_anonymous_is_401_and_stamps_no_proof"],
        na={"fresh": "A fresh proof does not change this provider step; it only mints or refreshes the stamp.",
            "expired": "An expired proof does not change this provider step; it only mints or refreshes the stamp.",
            "tenancy": "The proof is the caller's own session row; there is no foreign id."}),
    ("auth-reauth-social-factor", "POST"): E(
        "ReauthProof",
        states={"none": ["tests/accounts/test_flow_member_reauth_cells.py::test_a_bad_body_is_refused_with_4xx_and_stamps_no_proof"]},
        roles=["tests/accounts/test_flow_member_reauth_cells.py::test_anonymous_is_401_and_stamps_no_proof"],
        na={"fresh": "A fresh proof does not change this provider step; it only mints or refreshes the stamp.",
            "expired": "An expired proof does not change this provider step; it only mints or refreshes the stamp.",
            "tenancy": "The proof is the caller's own session row; there is no foreign id."}),
    ("auth-reauth-social-start", "POST"): E(
        "ReauthProof",
        states={"none": ["tests/accounts/test_flow_member_reauth_cells.py::test_a_bad_body_is_refused_with_4xx_and_stamps_no_proof"]},
        roles=["tests/accounts/test_flow_member_reauth_cells.py::test_anonymous_is_401_and_stamps_no_proof"],
        na={"fresh": "A fresh proof does not change this provider step; it only mints or refreshes the stamp.",
            "expired": "An expired proof does not change this provider step; it only mints or refreshes the stamp.",
            "tenancy": "The proof is the caller's own session row; there is no foreign id."}),
    ("auth-refresh", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_contexts.py::test_each_cookie_rotates_and_logout_leaves_other_contexts_alive", "tests/account_split/test_p2_contexts.py::test_wrong_cookie_kind_or_tenant_is_never_consumed", "tests/accounts/test_claim_session_contract_p7.py::test_refresh_rotation_preserves_one_absolute_expiry_forever"], "closed_or_archived": ["tests/accounts/test_mfa_provider_sessions.py::test_provider_access_and_refresh_are_revoked_by_mfa_changes", "tests/tenant_migration/test_source_gate.py::test_login_and_refresh_remain_available_while_one_tenant_is_closed"]},
        tenancy=["tests/account_split/test_p2_contexts.py::test_wrong_cookie_kind_or_tenant_is_never_consumed", "tests/tenant_migration/test_source_gate.py::test_login_and_refresh_remain_available_while_one_tenant_is_closed", "tests/tenant_migration/test_source_gate.py::test_scoped_refusal_never_becomes_a_deployment_wide_423"],
    ),
    ("auth-reset-password", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_password_reset.py::test_legacy_links_cannot_reset_staff_or_platform_even_with_shared_email", "tests/accounts/test_factor_failures_m1d.py::test_phone_failed_attempts_and_consumption_survive_deletion_transaction_rollback", "tests/accounts/test_password_reset_deferred_failures.py::test_password_validation_failure_commits_the_attempt_before_raising"], "closed_or_archived": ["tests/events/programme/communications/test_broadcast_schedule.py::test_cancel_after_due_release_still_stops_unclaimed_worker", "tests/events/programme/communications/test_broadcast_schedule.py::test_early_worker_restart_cancel_and_later_recovery", "tests/events/programme/communications/test_broadcast_schedule.py::test_original_sender_withdrawal_cancels_scheduled_campaign"]},
        roles=["tests/account_split/test_p2_password_reset.py::test_legacy_links_cannot_reset_staff_or_platform_even_with_shared_email", "tests/events/programme/communications/test_broadcast_schedule.py::test_deadline_and_confirmation_cannot_be_bypassed_by_old_queue", "tests/messaging/test_barrier_m1h_b.py::test_failed_probe_without_bsuid_cannot_open_with_unmapped_stop"],
        tenancy=["tests/notifications/test_browser_firebase_proof.py::test_completed_switch_fences_other_space_delivery"],
    ),
    ("auth-email-change", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_email_change_2263.py::test_a_taken_address_answers_the_same"], "closed_or_archived": ["tests/accounts/test_email_change_2263.py::test_it_needs_a_recent_sign_in"]},
        roles=["tests/accounts/test_email_change_2263.py::test_it_needs_a_recent_sign_in"],
        na={"tenancy": "The account changed is always the caller's own; no id is accepted."}),
    ("auth-email-change-confirm", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_email_change_2263.py::test_the_address_moves_on_confirmation_and_every_session_ends"], "closed_or_archived": ["tests/accounts/test_email_change_2263.py::test_the_link_works_once_and_only_for_who_asked"]},
        roles=["tests/accounts/test_email_change_2263.py::test_it_needs_a_recent_sign_in"],
        na={"tenancy": "The account changed is always the caller's own; no id is accepted."}),
    ("auth-security-alerts-not-me", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_security_alert_delivery_recovery.py::test_definite_failure_can_recover_and_unknown_acceptance_is_held", "tests/accounts/test_security_alerts.py::test_completing_a_reset_expires_every_outstanding_alert", "tests/accounts/test_security_alerts.py::test_not_me_is_token_only"], "closed_or_archived": ["tests/accounts/test_security_alerts.py::test_expired_alert_is_refused", "tests/accounts/test_security_delivery_completion.py::test_expired_recovered_link_is_uniformly_refused"]},
    ),
    ("command", "account_unification_report"): E(
        "Command",
    ),
    ("command", "add_identity_provider"): E(
        "Command",
        seen=["tests/accounts/test_hosted_idp_config.py::test_env_seeding_is_idempotent_and_creates_a_disabled_row", "tests/accounts/test_hosted_idp_config.py::test_installer_seeding_of_firebase_and_its_refusals"],
    ),
    ("command", "configure_social_auth"): E(
        "Command",
        seen=["tests/accounts/test_configure_social_auth_p9.py::test_calling_with_nothing_is_an_error_not_a_silent_noop", "tests/accounts/test_configure_social_auth_p9.py::test_clear_removes_the_credentials", "tests/accounts/test_configure_social_auth_p9.py::test_configuring_google_publishes_it_to_the_login_screen", "tests/accounts/test_configure_social_auth_p9.py::test_setting_one_client_id_does_not_wipe_another", "tests/accounts/test_configure_social_auth_p9.py::test_whitespace_is_stripped"],
    ),
    ("command", "login_security"): E(
        "Command",
    ),
    ("command", "provision_native_app_registrations"): E(
        "Command",
    ),
    ("command", "reset_mfa"): E(
        "Command",
        seen=["tests/accounts/test_mfa_reset_rule.py::test_host_command"],
    ),
    ("command", "set_login_methods"): E(
        "Command",
        seen=["tests/accounts/test_install_login_methods.py::test_command_empty_selection_and_audit", "tests/accounts/test_install_login_methods.py::test_command_invalid_providers_leave_no_row", "tests/accounts/test_install_login_methods.py::test_command_reuses_stored_state_and_refuses_stranding_members", "tests/accounts/test_install_login_methods.py::test_simultaneous_removals_refused_by_form_and_command"],
    ),
    ("command", "staff_mfa_readiness"): E(
        "Command",
        seen=["tests/accounts/test_mfa_reset_rule.py::test_readiness_lists_unenrolled_staff"],
    ),
    ("control-action", "accounts.ipautoblock.unblock_selected"): E(
        "AdminAction",
        seen=["tests/accounts/test_ip_rules_admin.py::test_control_blocks_changelist_and_unblock_action"],
    ),
    ("control-action", "accounts.platformpiiaccessgrant.close_own_windows"): E(
        "AdminAction",
    ),
    ("control-action", "accounts.user.disable_account"): E(
        "AdminAction",
        seen=["tests/accounts/test_control_disable.py::test_control_action_needs_step_up_and_a_reason"],
    ),
    ("control-action", "accounts.user.enable_account"): E(
        "AdminAction",
    ),
    ("control-action", "accounts.user.reset_password_selected"): E(
        "AdminAction",
        seen=["tests/accounts/test_password_reset_invalidation.py::test_django_admin_reset_action_invalidates_an_issued_otp", "tests/test_admin_parity_actions.py::test_user_admin_password_reset_blocks_platform_staff", "tests/test_admin_parity_actions.py::test_user_admin_password_reset_reveals_temp_password_once_and_audits"],
    ),
    ("control-action", "accounts.user.reset_two_step"): E(
        "AdminAction",
    ),
}


# GAP-MEMBER2 promotion of its seeded routes (decisions 1150, 1172).
from .member_gap_gmem import apply as _apply_gmem  # noqa: E402

_apply_gmem(EDIT_FLOW_MATRIX)
