"""Edit-flow registry for the `integrations` module (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-chat-template", "DELETE"): E(
        "generic",
    ),
    ("admin-chat-template", "PATCH"): E(
        "generic",
    ),
    ("admin-chat-templates", "POST"): E(
        "generic",
    ),
    ("admin-organization-email-sender", "PUT"): E(
        "generic",
        states={"live": ["tests/l2_local/test_org_sender.py::test_org_admin_and_superadmin_edit_and_every_change_is_audited"]},
    ),
    ("admin-platform-attestation-settings", "PATCH"): E(
        "generic",
    ),
    ("admin-platform-chat-template", "DELETE"): E(
        "generic",
    ),
    ("admin-platform-chat-template", "PATCH"): E(
        "generic",
    ),
    ("admin-platform-chat-templates", "POST"): E(
        "generic",
    ),
    ("admin-platform-firebase-web-settings", "PATCH"): E(
        "generic",
    ),
    ("admin-platform-login-methods", "PATCH"): E(
        "generic",
        states={"live": ["tests/accounts/test_platform_login_methods_values_uxd.py::test_patch_cannot_write_the_read_only_switches"]},
        roles=["tests/accounts/test_platform_login_methods_values_uxd.py::test_patch_cannot_write_the_read_only_switches"],
    ),
    ("admin-platform-push-settings", "PATCH"): E(
        "generic",
    ),
    ("admin-platform-push-settings-test", "POST"): E(
        "generic",
    ),
    ("admin-platform-sms-settings", "PATCH"): E(
        "generic",
    ),
    ("admin-platform-sms-settings-test", "POST"): E(
        "generic",
    ),
    ("admin-platform-whatsapp-settings", "PATCH"): E(
        "generic",
    ),
    ("admin-platform-whatsapp-settings-test", "POST"): E(
        "generic",
    ),
    ("command", "flush_email_outbox"): E(
        "Command",
        states={"run": ["tests/integrations/test_lane_d_review_delivery.py::test_redacted_or_unregistered_empty_email_still_cannot_retry"]},
        roles=["tests/integrations/test_lane_d_review_delivery.py::test_redacted_or_unregistered_empty_email_still_cannot_retry"],
    ),
    ("command", "notification_cutover"): E(
        "Command",
        seen=["tests/integrations/test_fm_cutover_audit.py::test_command_refuses_nonoperator_account_for_attribution", "tests/integrations/test_fm_cutover_audit.py::test_failed_verification_rolls_back_signoffs_and_emits_no_success", "tests/integrations/test_fm_cutover_audit.py::test_management_checkpoints_capture_operator_and_no_snapshot_secrets", "tests/integrations/test_fm_cutover_audit.py::test_omitted_command_operator_records_system_attribution"],
    ),
    ("contract-channel", "PATCH"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_surfaces.py::test_org_grant_permits_catalog_edit_but_not_membership_authority", "tests/account_split/test_p3_http_control.py::test_shared_http_contract_list_create_policy_and_capabilities", "tests/accounts/test_account_self_service.py::test_member_edits_contact_fields_and_audits_names_only"], "closed_or_archived": ["tests/admin_api/test_flow_staff_1_0_0.py::test_role_assign_route_refuses_a_revoked_staff_row", "tests/analytics/test_my_usage_m1f4.py::test_monthly_charts_use_tenant_zone_and_exclude_cancelled_bookings", "tests/analytics/test_web_telemetry_config.py::test_missing_app_and_malformed_row_fail_closed_and_can_be_repaired"]},
        roles=["tests/account_split/test_p3_http_control.py::test_shared_http_contract_list_create_policy_and_capabilities", "tests/accounts/test_flow_member_passkey_phone_cells.py::test_anonymous_cannot_rename_or_remove_a_passkey", "tests/accounts/test_platform_login_methods_values_uxd.py::test_patch_cannot_write_the_read_only_switches"],
        tenancy=["tests/accounts/test_flow_member_passkey_phone_cells.py::test_a_foreign_passkey_id_is_404_for_rename_and_remove_and_changes_nothing", "tests/accounts/test_reauthentication_boundaries.py::test_recent_proof_never_expands_cross_tenant_role_authority", "tests/admin_api/test_flow_staff_matrix_1_0_0.py::test_staff_role_routes_hide_foreign_ids"],
    ),
    ("contract-endpoint-revoke", "DELETE"): E(
        "generic",
        states={"live": ["tests/p3_wire/test_member_auth.py::test_member_jwt_can_start_verify_revoke_and_replace_own_preferences"]},
    ),
    ("contract-endpoint-start", "POST"): E(
        "generic",
        states={"live": ["tests/p2_wa_twilio/test_callbacks.py::test_browser_verification_route_cannot_supply_destination", "tests/p3_review4/test_oauth_and_endpoints.py::test_start_returns_state_bound_challenge_without_changing_redirect", "tests/p3_wire/test_member_auth.py::test_member_jwt_can_start_verify_revoke_and_replace_own_preferences"]},
        roles=["tests/p2_wa_twilio/test_callbacks.py::test_browser_verification_route_cannot_supply_destination"],
    ),
    ("contract-endpoint-verify", "POST"): E(
        "generic",
        states={"live": ["tests/p3_wire/test_member_auth.py::test_member_jwt_can_start_verify_revoke_and_replace_own_preferences"]},
    ),
    ("contract-preferences", "PUT"): E(
        "generic",
        states={"live": ["tests/integrations/test_reconciliation_cross_lane.py::test_explicit_selection_enable_lifts_only_own_legacy_veto", "tests/p3_wire/test_member_auth.py::test_member_jwt_can_start_verify_revoke_and_replace_own_preferences"]},
    ),
    ("contract-test", "POST"): E(
        "generic",
    ),
    ("control-action", "integrations.emaillog.retry_selected"): E(
        "AdminAction",
        seen=["tests/test_admin_parity_actions.py::test_email_retry_action_routes_through_service_and_rejects_non_failed"],
    ),
    ("control-action", "integrations.notificationdeliverylog.requeue_failed_deliveries"): E(
        "AdminAction",
    ),
    ("delivery-log-retry", "POST"): E(
        "generic",
    ),
    ("delivery-test", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_superadmin_space_surfaces.py::test_superadmin_sends_a_space_test_email_to_themselves"]},
    ),
    ("email-bounce-webhook", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p3_invitations.py::test_delivery_failure_keeps_account_and_no_provider_secrets", "tests/accounts/saved_details/test_foreign_census_cx9_wp4r3a.py::test_every_addressed_provider_method_has_identical_foreign_and_missing_refusals", "tests/accounts/saved_details/test_route_census_cx9_wp4r3a.py::test_every_provider_method_refuses_ineligible_identity_without_dml"], "closed_or_archived": ["tests/integrations/test_lane_d_custody_gate.py::test_custody_alarm_uses_real_dispatch_under_closed_gate", "tests/payments/test_archived_space_payments.py::test_raw_stripe_webhook_settles_after_archival", "tests/payments/test_archived_space_payments.py::test_razorpay_webhook_settles_after_archival"]},
        roles=["tests/accounts/test_claim_session_contract_p7.py::test_every_refused_matrix_entry_returns_403", "tests/accounts/test_security_alert_delivery_recovery.py::test_broker_failure_falls_back_and_repeated_claim_cannot_send_twice", "tests/apiclients/test_item18_new_routes_bearer.py::test_bearer_tokens_cannot_make_linked_writes_but_keep_ordinary_reads"],
        tenancy=["tests/accounts/saved_details/test_foreign_census_cx9_wp4r3a.py::test_every_addressed_provider_method_has_identical_foreign_and_missing_refusals", "tests/analytics/test_delivery_m1f1.py::test_bounce_exact_correlation_tenant_dedupe_and_complaints", "tests/bookings/test_signed_target_admission_cx11b_prodfix1.py::test_nonce_cannot_be_moved_into_legacy_body_before_tenant_resolution"],
    ),
    ("email-suppression-delete", "DELETE"): E(
        "generic",
    ),
    ("email-suppression-list", "POST"): E(
        "generic",
        states={"live": ["tests/test_email_preferences_f2.py::test_manual_suppression_api_is_scoped_audited_and_does_not_echo_address"]},
    ),
    ("member-messaging-consent", "POST"): E(
        "MessagingConsent",
        states={"none": ["tests/messaging/test_flow_member_consent_states.py::test_opt_in_then_out_then_in_appends_a_row_each_time_and_the_state_follows_the_last"],
                "opted_in": ["tests/messaging/test_flow_member_consent_states.py::test_opt_in_then_out_then_in_appends_a_row_each_time_and_the_state_follows_the_last"],
                "opted_out": ["tests/messaging/test_flow_member_consent_states.py::test_opt_in_then_out_then_in_appends_a_row_each_time_and_the_state_follows_the_last"],
                "phone_unverified": ["tests/messaging/test_flow_member_consent_states.py::test_opt_in_without_a_verified_phone_is_409_phone_unverified_but_opt_out_is_allowed"],
                "no_sender": ["tests/messaging/test_flow_member_consent_states.py::test_opt_in_with_no_sender_configured_is_a_typed_400_and_writes_nothing"]},
        roles=["tests/messaging/test_flow_member_consent_states.py::test_anonymous_is_401_and_a_non_member_is_404_and_writes_nothing"],
        tenancy=["tests/messaging/test_flow_member_consent_states.py::test_anonymous_is_401_and_a_non_member_is_404_and_writes_nothing"]),
    ("messaging-meta", "POST"): E(
        "generic",
    ),
    ("messaging-meta-platform", "POST"): E(
        "generic",
        states={"live": ["tests/messaging/test_webhooks_m1h_b.py::test_meta_challenge_signature_and_foreign_phone_id", "tests/messaging/test_webhooks_m1h_b.py::test_meta_contacts_context_alias_stop_and_no_plaintext_payload", "tests/messaging/test_webhooks_m1h_b.py::test_meta_db_failure_returns_500"], "closed_or_archived": ["tests/messaging/test_webhooks_m1h_b.py::test_retired_meta_secret_verification_window"]},
        tenancy=["tests/messaging/test_webhooks_m1h_b.py::test_meta_challenge_signature_and_foreign_phone_id"],
    ),
    ("messaging-settings", "PATCH"): E(
        "generic",
        states={"live": ["tests/messaging/test_api_m1h.py::test_settings_secrets_are_write_only_and_reauthentication_is_required"]},
    ),
    ("messaging-test", "POST"): E(
        "generic",
        states={"live": ["tests/messaging/test_routes_m1h_b.py::test_origin_targets_for_test_and_member_routes", "tests/messaging/test_routes_m1h_b.py::test_test_send_own_verified_consented_phone_and_audit", "tests/messaging/test_routes_m1h_b.py::test_test_send_refuses_unverified_or_unconsented_and_is_throttled"]},
    ),
    ("messaging-twilio-inbound", "POST"): E(
        "generic",
    ),
    ("messaging-twilio-platform-inbound", "POST"): E(
        "generic",
    ),
    ("messaging-twilio-platform-status", "POST"): E(
        "generic",
        states={"live": ["tests/messaging/test_webhooks_m1h_b.py::test_twilio_query_string_is_signed_verbatim", "tests/messaging/test_webhooks_m1h_b.py::test_twilio_repeated_values_port_variants_and_json_refusal"]},
    ),
    ("messaging-twilio-status", "POST"): E(
        "generic",
    ),
    ("notification-discord-inbound", "POST"): E(
        "generic",
    ),
    ("notification-discord-install", "POST"): E(
        "generic",
    ),
    ("notification-discord-oauth", "POST"): E(
        "generic",
    ),
    ("notification-mattermost-inbound", "POST"): E(
        "generic",
    ),
    ("notification-mattermost-install", "POST"): E(
        "generic",
    ),
    ("notification-mattermost-oauth", "POST"): E(
        "generic",
    ),
    ("notification-slack-inbound", "POST"): E(
        "generic",
    ),
    ("notification-slack-install", "POST"): E(
        "generic",
    ),
    ("notification-slack-oauth", "POST"): E(
        "generic",
    ),
    ("notification-timing-policy", "PATCH"): E(
        "generic",
        states={"live": ["tests/test_quiet_hours_digests.py::test_timing_policy_requires_scoped_manager_and_never_returns_signing_secret"]},
    ),
    ("push-device-detail", "DELETE"): E(
        "PushDevice",
        states={"active": ["tests/test_native_push.py::test_push_device_delete_is_owner_only", "tests/integrations/test_flow_member_push_device_states.py::test_register_is_201_then_200_for_the_same_token_and_revives_an_inactive_device"],
                "inactive": ["tests/integrations/test_flow_member_push_device_states.py::test_removing_an_inactive_device_is_204_and_keeps_the_first_stamp_and_audit_entry"]},
        roles=["tests/integrations/test_flow_member_push_device_states.py::test_foreign_device_other_space_and_anonymous_are_refused_and_change_nothing"],
        tenancy=["tests/integrations/test_flow_member_push_device_states.py::test_foreign_device_other_space_and_anonymous_are_refused_and_change_nothing"]),
    ("push-device-list-create", "POST"): E(
        "PushDevice",
        states={"active": ["tests/integrations/test_flow_member_push_device_states.py::test_register_is_201_then_200_for_the_same_token_and_revives_an_inactive_device", "tests/integrations/test_flow_member_push_device_states.py::test_a_token_owned_by_another_account_is_409_and_the_owner_keeps_it", "tests/integrations/test_flow_member_push_device_states.py::test_identity_that_does_not_match_the_attested_device_is_403_and_stores_nothing"],
                "inactive": ["tests/integrations/test_flow_member_push_device_states.py::test_register_is_201_then_200_for_the_same_token_and_revives_an_inactive_device"]},
        roles=["tests/integrations/test_flow_member_push_device_states.py::test_foreign_device_other_space_and_anonymous_are_refused_and_change_nothing"],
        tenancy=["tests/integrations/test_flow_member_push_device_states.py::test_foreign_device_other_space_and_anonymous_are_refused_and_change_nothing"]),
    ("reminder-messaging", "PATCH"): E(
        "generic",
    ),
    ("reminder-messaging-preview", "POST"): E(
        "generic",
    ),
    ("telegram-test-alert", "POST"): E(
        "generic",
        states={"live": ["tests/test_telegram_integration.py::test_suspended_user_cannot_send_telegram_test_alert", "tests/test_telegram_integration.py::test_test_alert_delivery_failure_returns_delivered_false_not_500", "tests/test_telegram_integration.py::test_test_alert_unconfigured_returns_delivered_false_with_detail"]},
        roles=["tests/test_telegram_integration.py::test_suspended_user_cannot_send_telegram_test_alert"],
    ),
    ("telegram-webhook", "POST"): E(
        "generic",
        states={"live": ["tests/backup/test_recovery_gate.py::test_quarantine_gate_is_global_and_runs_before_endpoint_authentication", "tests/census/test_webhooks_census_D02.py::test_telegram_callback_redelivery_remains_inert", "tests/integrations/test_cross_audit_channel_contract_cx9_wp6.py::test_secret_authenticated_anonymous_telegram_callback_is_inert_even_on_replay"], "closed_or_archived": ["tests/p2_telegram/test_policy.py::test_closed_tenant_gate_acknowledges_without_consuming", "tests/p2_telegram/test_proofs.py::test_secret_fails_closed_before_lookup", "tests/p2_telegram/test_proofs.py::test_unset_secret_fails_closed"]},
        roles=["tests/integrations/test_cross_audit_channel_contract_cx9_wp6.py::test_secret_authenticated_anonymous_telegram_callback_is_inert_even_on_replay"],
        tenancy=["tests/p2_telegram/test_policy.py::test_closed_tenant_gate_acknowledges_without_consuming", "tests/p2_telegram/test_proofs.py::test_private_start_binds_account_tenant_and_sender"],
    ),
    ("whatsapp-meta-webhook", "POST"): E(
        "generic",
        states={"live": ["tests/census/test_provider_webhooks_census_D02.py::test_whatsapp_meta_stop_redelivery_keeps_one_ingress_receipt", "tests/integrations/test_reconciliation_signed_webhooks.py::test_signed_meta_alias_only_stop_is_durable_without_sms_identity", "tests/p3_wire/test_whatsapp.py::test_mounted_meta_webhook_enforces_handshake_signature_and_generation"]},
    ),
    ("whatsapp-template-list", "POST"): E(
        "generic",
    ),
    ("whatsapp-twilio-inbound", "POST"): E(
        "generic",
        states={"live": ["tests/integrations/test_fm_callback_urls.py::test_recreated_channel_keeps_old_callback_identity_and_expiry", "tests/integrations/test_reconciliation_signed_webhooks.py::test_bad_twilio_signature_does_not_create_receipt_or_suppression", "tests/integrations/test_reconciliation_signed_webhooks.py::test_signed_twilio_stop_is_stored_while_channel_is_disabled"], "closed_or_archived": ["tests/integrations/test_reconciliation_signed_webhooks.py::test_retired_twilio_secret_authenticates_only_its_old_generation"]},
    ),
    ("whatsapp-twilio-status", "POST"): E(
        "generic",
        states={"live": ["tests/census/test_provider_webhooks_census_D02.py::test_whatsapp_twilio_redelivery_keeps_one_ingress_receipt"]},
    ),
    ("whatsapp-twilio-template-refresh", "POST"): E(
        "generic",
        states={"live": ["tests/p2_wa_twilio/test_approvals_guards.py::test_cross_tenant_manager_cannot_refresh", "tests/p2_wa_twilio/test_approvals_guards.py::test_other_roles_cannot_refresh_credentials_or_templates", "tests/p2_wa_twilio/test_approvals_guards.py::test_refresh_batches_are_bounded_and_unknown_fields_refused"]},
        roles=["tests/p2_wa_twilio/test_approvals_guards.py::test_cross_tenant_manager_cannot_refresh", "tests/p2_wa_twilio/test_approvals_guards.py::test_other_roles_cannot_refresh_credentials_or_templates", "tests/p2_wa_twilio/test_approvals_guards.py::test_rotation_during_provider_approval_cannot_approve_next_installation"],
        tenancy=["tests/p2_wa_twilio/test_approvals_guards.py::test_cross_tenant_manager_cannot_refresh"],
    ),
}


# GAP-MEMBER2 promotion of its seeded routes (decisions 1150, 1172).
from .member_gap_gmem import apply as _apply_gmem  # noqa: E402

_apply_gmem(EDIT_FLOW_MATRIX)
