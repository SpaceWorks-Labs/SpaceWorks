"""Evidence for ``member_gap_gm2b.apply`` (GAP-MEMBER2B, decisions 1169, 1172): every node id an existing test."""
from __future__ import annotations

_A = "tests/accounts/"
_CMD = _A + "test_commands_gm2b.py::"
_CTL = _A + "test_control_actions_gm2b.py::"
_PRO = "tests/apiclients/test_oauth_protocol_gm2b.py::"
_PC = "tests/api_r2/test_person_credentials.py::"
_MR = _A + "test_mfa_reset_rule.py::"
_IL = _A + "test_install_login_methods.py::"
_CX6 = "tests/apiclients/test_control_decisions_cx6.py::"
_EDGE = "tests/apiclients/test_oauth_management_edges_cx6.py::"

HOST_CMD = {"roles": "Host-side operator command (shell access is the gate); there is no HTTP role.",
            "tenancy": "Host-side operator command; it is not addressed by a tenant id."}
NO_TENANT = {"tenancy": "Superadmin-only /control/ list action: the superadmin addresses every row by design and every "
                        "other actor is refused 403 by the control gate (the roles cell)."}
ROLES = [_CTL + "test_every_control_action_redirects_anonymous_and_answers_member_and_space_manager_403_with_no_change"]


def _cmd(run, rerun):
    return {"states": {"run": run, "rerun_idempotent": rerun}, "na": HOST_CMD}


def _act(allowed, refused):
    return {"states": {"allowed_rows": allowed, "refused_rows": refused}, "roles": ROLES, "na": NO_TENANT}


_UNBLOCK = [_CTL + "test_unblock_selected_lifts_the_chosen_block_and_a_lifted_block_changes_nothing"]
_DISABLE = [_CTL + "test_disable_and_enable_account_change_one_person_and_refuse_a_platform_account_and_a_pair"]
_RESTRICT = [_CTL + "test_restrict_and_restore_access_change_the_selected_person_only"]
_MIXED = ["tests/stage4/test_s4d_access_writers.py::test_control_bulk_writers_refuse_mixed_lifecycle_targets"]
_PAR = "tests/test_admin_parity_actions.py::"

EVIDENCE = {
    ("command", "account_unification_report"): _cmd(
        [_A + "test_unification_report.py::test_text_report_lists_security_context"],
        [_A + "test_unification_report.py::test_a_unified_database_has_nothing_to_convert_and_a_stable_digest"]),
    ("command", "add_identity_provider"): _cmd(
        [_A + "test_hosted_idp_config.py::test_installer_seeding_of_firebase_and_its_refusals"],
        [_A + "test_hosted_idp_config.py::test_env_seeding_is_idempotent_and_creates_a_disabled_row"]),
    ("command", "configure_social_auth"): _cmd(
        [_A + "test_configure_social_auth_p9.py::test_configuring_google_publishes_it_to_the_login_screen"],
        [_CMD + "test_configure_social_auth_sets_the_web_id_and_a_second_identical_run_changes_nothing"]),
    ("command", "login_security"): _cmd(
        [_A + "test_login_security_command.py::test_allow_adds_a_canonical_rule_owned_by_the_superadmin"],
        [_CMD + "test_login_security_allow_adds_one_rule_and_allowing_again_keeps_one_row",
         _CMD + "test_login_security_unblock_lifts_a_block_and_a_second_unblock_lifts_none"]),
    ("command", "provision_native_app_registrations"): _cmd(
        [_CMD + "test_provision_native_app_registrations_dry_run_then_create_writes_one_approved_global_row"],
        [_CMD + "test_provision_native_app_registrations_a_second_run_creates_nothing"]),
    ("command", "reset_mfa"): _cmd(
        [_MR + "test_host_command"],
        [_CMD + "test_reset_mfa_a_second_reset_leaves_the_person_with_no_factor_and_an_unknown_name_is_refused"]),
    ("command", "set_login_methods"): _cmd(
        [_IL + "test_command_empty_selection_and_audit"],
        [_IL + "test_command_reuses_stored_state_and_refuses_stranding_members"]),
    ("command", "staff_mfa_readiness"): _cmd(
        [_MR + "test_readiness_lists_unenrolled_staff"],
        [_CMD + "test_staff_mfa_readiness_is_read_only_and_a_second_run_prints_the_same_report"]),
    ("command", "analytics_sync"): _cmd(
        [_CMD + "test_analytics_sync_command_reports_unchanged_then_a_forced_rebuild"],
        [_CMD + "test_analytics_sync_command_reports_unchanged_then_a_forced_rebuild"]),
    ("command", "api_client_enforcement_report"): _cmd(
        ["tests/test_apiclient_enforcement_staging.py::test_enforcement_report_names_legacy_client"],
        [_CMD + "test_api_client_enforcement_report_lists_a_legacy_client_and_a_second_run_is_identical"]),
    ("command", "flush_email_outbox"): _cmd(
        ["tests/integrations/test_lane_d_review_delivery.py::test_redacted_or_unregistered_empty_email_still_cannot_retry"],
        ["tests/integrations/test_flush_outbox_gm2b.py::test_a_second_flush_retries_nothing_and_leaves_the_log_and_audit_as_the_first_run_made_them"]),
    ("command", "notification_cutover"): _cmd(
        ["tests/integrations/test_fm_cutover_audit.py::test_management_checkpoints_capture_operator_and_no_snapshot_secrets"],
        ["tests/integrations/test_fm_cutover_audit.py::test_management_checkpoints_capture_operator_and_no_snapshot_secrets"]),
    ("control-action", "accounts.ipautoblock.unblock_selected"): _act(_UNBLOCK, _UNBLOCK),
    ("control-action", "accounts.platformpiiaccessgrant.close_own_windows"): _act(
        [_CTL + "test_close_own_windows_closes_only_the_signed_in_superadmins_open_window"],
        [_CTL + "test_close_own_windows_closes_only_the_signed_in_superadmins_open_window"]),
    ("control-action", "accounts.user.disable_account"): _act(_DISABLE, _DISABLE),
    ("control-action", "accounts.user.enable_account"): _act(_DISABLE, _DISABLE),
    ("control-action", "accounts.user.reset_password_selected"): _act(
        [_PAR + "test_user_admin_password_reset_reveals_temp_password_once_and_audits"],
        [_PAR + "test_user_admin_password_reset_blocks_platform_staff"]),
    ("control-action", "accounts.user.reset_two_step"): _act(
        [_CTL + "test_reset_two_step_clears_one_person_and_refuses_a_pair_and_a_short_reason"],
        [_CTL + "test_reset_two_step_clears_one_person_and_refuses_a_pair_and_a_short_reason"]),
    ("control-action", "accounts.user.restrict_access"): _act(_RESTRICT, _MIXED),
    ("control-action", "accounts.user.restore_access"): _act(_RESTRICT, _MIXED),
    ("control-action", "apiclients.apikeyrequest.approve_and_issue"): _act(
        [_CX6 + "test_control_batch_approval_skips_decided_rows_and_preserves_invalid_pending_requests"],
        [_CX6 + "test_control_batch_approval_skips_decided_rows_and_preserves_invalid_pending_requests"]),
    ("control-action", "apiclients.apikeyrequest.reject_selected"): _act(
        [_CX6 + "test_control_batch_rejection_counts_only_new_decisions"],
        [_CX6 + "test_control_batch_rejection_counts_only_new_decisions"]),
    ("control-action", "axes.accessattempt.cleanup_expired_attempts"): _act(
        [_CTL + "test_axes_cleanup_removes_the_expired_attempt_and_keeps_a_fresh_one"],
        [_CTL + "test_axes_cleanup_removes_the_expired_attempt_and_keeps_a_fresh_one"]),
    ("control-action", "oauth2_provider.accesstoken.revoke_tokens"): _act(
        [_CTL + "test_revoke_tokens_removes_the_chosen_access_token_and_revokes_the_chosen_refresh_token"],
        [_CTL + "test_revoke_tokens_removes_the_chosen_access_token_and_revokes_the_chosen_refresh_token"]),
    ("control-action", "oauth2_provider.refreshtoken.revoke_tokens"): _act(
        [_CTL + "test_revoke_tokens_removes_the_chosen_access_token_and_revokes_the_chosen_refresh_token"],
        [_CTL + "test_revoke_tokens_removes_the_chosen_access_token_and_revokes_the_chosen_refresh_token"]),
    ("control-action", "integrations.emaillog.retry_selected"): _act(
        [_PAR + "test_email_retry_action_routes_through_service_and_rejects_non_failed"],
        [_PAR + "test_email_retry_action_routes_through_service_and_rejects_non_failed"]),
    ("control-action", "integrations.notificationdeliverylog.requeue_failed_deliveries"): _act(
        ["tests/test_notification_requeue_action.py::test_requeue_moves_only_failed_rows_audits_and_enqueues"],
        ["tests/test_notification_requeue_action.py::test_requeue_moves_only_failed_rows_audits_and_enqueues"]),
    ("auth-access-token-revoke", "DELETE"): {
        "states": {"live": [_PRO + "test_a_person_revokes_their_own_token_and_another_persons_id_answers_like_a_missing_one"]},
        "tenancy": [_PRO + "test_a_person_revokes_their_own_token_and_another_persons_id_answers_like_a_missing_one"]},
    ("auth-connected-app-revoke", "DELETE"): {
        "states": {"closed_or_archived": [_EDGE + "test_disconnect_is_owner_scoped_and_replay_emits_no_second_audit"]},
        "tenancy": [_EDGE + "test_disconnect_is_owner_scoped_and_replay_emits_no_second_audit"]},
    ("auth-oauth-consent", "POST"): {
        "states": {"closed_or_archived": [_PC + "test_denied_consent_returns_access_denied_to_the_app",
                                          _PC + "test_app_cannot_ask_for_unregistered_scopes_and_switched_off_apps_stop"]}},
    ("authorize", "*"): {
        "states": {"live": [_PRO + "test_authorize_redirects_the_browser_to_the_console_consent_screen_with_the_same_query"]},
        "na": {"closed_or_archived": "A stateless redirect that reads no row; a closed or unknown app is refused at the "
                                     "consent route it redirects to (test_app_cannot_ask_for_unregistered_scopes_and_switched_off_apps_stop)."}},
    ("token", "*"): {"states": {"closed_or_archived": [
        _PRO + "test_token_refuses_a_replayed_code_and_a_wrong_client_secret_with_the_typed_oauth_error"]}},
    ("revoke-token", "*"): {"states": {
        "live": [_PRO + "test_revoke_removes_the_presented_token_and_a_wrong_client_secret_revokes_nothing"],
        "closed_or_archived": [_PRO + "test_revoke_removes_the_presented_token_and_a_wrong_client_secret_revokes_nothing"]}},
    ("introspect", "*"): {"states": {
        "live": [_PRO + "test_introspect_is_refused_to_a_token_without_the_introspection_scope_and_to_anonymous_callers"],
        "closed_or_archived": [_PRO + "test_introspect_is_refused_to_a_token_without_the_introspection_scope_and_to_anonymous_callers"]}},
}

_WH = "tests/messaging/test_webhooks_m1h_b.py::"
_P2 = "tests/p2_chat/"
_WA = "tests/p2_wa_twilio/"
_OAUTH = [_P2 + "test_oauth.py::test_proven_endpoint_consumes_state_once",
          _P2 + "test_oauth.py::test_oauth_identity_is_fetched_from_provider_never_browser_ids"]
_OAUTH_CLOSED = [_P2 + "test_oauth.py::test_state_cannot_cross_account_installation_or_expiry"]


def _states(live, closed):
    return {"states": {"live": live, "closed_or_archived": closed}}


EVIDENCE.update({
    ("messaging-twilio-platform-inbound", "POST"): _states(
        [_WH + "test_optout_precedence_keywords_and_twiml"], [_WH + "test_twilio_rejects_wrong_url_fields_and_bindings"]),
    ("messaging-twilio-platform-status", "POST"): _states(
        [_WH + "test_valid_twilio_status_early_callback_duplicate_and_billed_segments"],
        [_WH + "test_twilio_rejects_wrong_url_fields_and_bindings", _WH + "test_retired_credentials_window_and_wipe"]),
    ("whatsapp-twilio-status", "POST"): {"states": {"closed_or_archived": [
        _WA + "test_callbacks.py::test_old_generation_callback_refused_after_rotation"]}},
    ("whatsapp-twilio-template-refresh", "POST"): {"states": {"closed_or_archived": [
        _WA + "test_approvals_guards.py::test_frozen_tenant_still_commits_stop_protection_and_holds_optional_writes"]}},
    ("messaging-test", "POST"): {"states": {"closed_or_archived": [
        "tests/messaging/test_routes_m1h_b.py::test_test_send_refuses_unverified_or_unconsented_and_is_throttled"]}},
})
for _kind in ("slack", "discord", "mattermost"):
    EVIDENCE[(f"notification-{_kind}-oauth", "POST")] = _states(_OAUTH, _OAUTH_CLOSED)
EVIDENCE[("notification-slack-install", "POST")] = _states(
    [_P2 + "test_routes.py::test_install_start_returns_pkce_url_without_credentials"],
    [_P2 + "test_routes.py::test_installation_rejects_unknown_or_browser_destination_fields"])
EVIDENCE[("notification-discord-install", "POST")] = _states(
    [_P2 + "test_installation.py::test_discord_registration_verifies_app_public_key_and_guild_before_rotation"],
    [_P2 + "test_installation.py::test_discord_registration_cannot_install_another_app_or_guild"])
EVIDENCE[("notification-mattermost-install", "POST")] = _states(
    [_P2 + "test_installation.py::test_mattermost_registration_requires_bot_and_rotates_encrypted_credentials"],
    [_P2 + "test_routes.py::test_installation_rejects_unknown_or_browser_destination_fields"])
EVIDENCE[("notification-slack-inbound", "POST")] = _states(
    [_P2 + "test_routes.py::test_signed_slack_url_challenge_and_interactivity_acknowledge"],
    [_P2 + "test_signatures.py::test_slack_signature_checks_exact_bytes_and_timestamp"])
EVIDENCE[("notification-discord-inbound", "POST")] = _states(
    [_P2 + "test_signatures.py::test_discord_signed_ping"], [_P2 + "test_signatures.py::test_discord_ed25519_authenticates_timestamp_and_body"])
EVIDENCE[("notification-mattermost-inbound", "POST")] = _states(
    [_P2 + "test_signatures.py::test_mattermost_token_callback_acknowledges_without_state_change"],
    [_P2 + "test_signatures.py::test_unsigned_invalid_json_is_rejected_before_parsing"])

_PCR = "tests/r2_parity_followups_local/test_provider_credentials.py::"
_CHAT = "tests/r2_parity_followups_local/test_space_chat_templates.py::"
_DLV = "tests/test_delivery_controls_f2.py::"
_RM = "tests/messaging/test_reminder_messaging.py::"
_PUSH_WA = _PCR + "test_push_and_whatsapp_checks"
_SMS_TEST = _PCR + "test_sms_test_sends_once_and_fails_safe"
_GLOBAL_OBJECT = ("Deployment-level superadmin object: there is no tenant id in the path and every other actor is refused "
                  "(test_role_sweep_gmem.py), so there is no foreign id to swap.")
EVIDENCE.update({
    ("admin-platform-sms-settings-test", "POST"): _states([_SMS_TEST], [_SMS_TEST]),
    ("admin-platform-push-settings-test", "POST"): _states([_PUSH_WA], [_PUSH_WA]),
    ("admin-platform-whatsapp-settings-test", "POST"): _states([_PUSH_WA], [_PUSH_WA]),
    ("admin-platform-sms-settings", "PATCH"): _states(
        [_PCR + "test_sms_secret_is_stored_encrypted_never_returned_and_audited_by_field"],
        [_PCR + "test_sms_secret_is_stored_encrypted_never_returned_and_audited_by_field"]),
    ("admin-platform-whatsapp-settings", "PATCH"): {"states": {"live": [_PUSH_WA]}},
    ("admin-chat-templates", "POST"): {"states": {"live": [_CHAT + "test_a_space_manager_adds_changes_and_removes_their_own_templates"]}},
    ("admin-chat-template", "PATCH"): _states([_CHAT + "test_a_space_manager_adds_changes_and_removes_their_own_templates"],
                                              [_CHAT + "test_a_space_manager_adds_changes_and_removes_their_own_templates"]),
    ("admin-chat-template", "DELETE"): {"states": {"live": [_CHAT + "test_a_space_manager_adds_changes_and_removes_their_own_templates"]}},
    ("delivery-log-retry", "POST"): _states(
        [_DLV + "test_retry_generation_prevents_repeated_clicks_even_if_enqueue_fails_again"],
        [_DLV + "test_retry_refuses_skips_and_cannot_reach_foreign_logs", _DLV + "test_retry_channel_off_returns_400_without_enqueue_or_audit",
         _DLV + "test_retry_of_a_row_already_removed_by_retention_is_a_typed_not_found"]),
    ("delivery-test", "POST"): {"states": {"closed_or_archived": [
        _DLV + "test_send_test_only_addresses_actor_or_an_explicit_scoped_destination"]}},
    ("email-suppression-list", "POST"): {"states": {"closed_or_archived": [
        "tests/test_email_preferences_f2.py::test_manual_suppression_api_is_scoped_audited_and_does_not_echo_address"]}},
    ("email-suppression-delete", "DELETE"): {"states": {"live": [
        "tests/test_email_preferences_f2.py::test_manual_suppression_api_is_scoped_audited_and_does_not_echo_address"]}},
    ("reminder-messaging", "PATCH"): _states(
        [_RM + "test_patch_saves_routing_and_wording_and_audits_field_names_only"],
        [_RM + "test_blanking_every_field_removes_the_row_and_reverts_to_defaults",
         _RM + "test_members_are_refused_and_a_module_off_space_is_404"]),
    ("reminder-messaging-preview", "POST"): {"states": {"live": [_RM + "test_preview_renders_sample_values_and_counts_sms_segments"]}},
})
for _k in (("admin-platform-ip-block-unblock", "POST"), ("admin-platform-ip-rule", "DELETE"), ("admin-platform-ip-rule", "PATCH"),
           ("admin-platform-native-app", "PATCH"), ("admin-platform-oidc-provider", "PATCH")):
    EVIDENCE[_k] = {"na": {"tenancy": _GLOBAL_OBJECT}}


def _merge_2c():
    """GAP-MEMBER2C: fold its evidence into the same entries (no duplicate keys, merge-only)."""
    from .member_gap_gm2c_data import EVIDENCE_2C

    for key, add in EVIDENCE_2C.items():
        into = EVIDENCE.setdefault(key, {})
        for part in ("states", "na"):
            for state, value in add.get(part, {}).items():
                into.setdefault(part, {}).setdefault(state, value)
        for part in ("roles", "tenancy"):
            if part in add:
                into.setdefault(part, add[part])


_merge_2c()
