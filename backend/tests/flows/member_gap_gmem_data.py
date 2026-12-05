"""Data for ``member_gap_gmem.apply`` (GAP-MEMBER2, decision 1172): state evidence per route, every node id an existing test."""
from __future__ import annotations

_C = "tests/accounts/"
_PII = _C + "test_platform_pii_access.py::"
_PAR = "tests/control_restructure_local/test_console_parity_api.py::"
_NAPP = "tests/r2_parity_followups_local/test_native_apps.py::"
_NEW = _C + "test_console_closed_states_gmem.py::"
_GR = "tests/analytics_l25/"
_TEL = "tests/analytics/test_telemetry_isolation.py::"
_WTC = "tests/analytics/test_web_telemetry_config.py::"
_DEL = _C + "test_account_deletion.py::"
_RM = _C + "test_account_restore_m1d.py::"
_RD = _C + "test_account_restore_delivery_m1d.py::"
_RN = _C + "test_account_restore_native_m1d.py::"
_MP = _C + "test_gap_merge_passkey.py::"
_LR = _C + "test_login_risk.py::"
_LA = _C + "test_logout_all_m1g.py::"
_GC = _GR + "test_grafana_credentials.py::"
_GA = _GR + "test_grafana_access.py::"
_GL = _GR + "test_grafana_live.py::"
_IPR = _PAR + "test_ip_rules_add_change_delete_with_the_control_audit_rows"
_IPDEL = [_NEW + "test_a_deleted_ip_rule_is_404_for_patch_and_delete_and_the_second_delete_audits_nothing",
          _NEW + "test_an_unknown_ip_rule_id_is_404_for_the_superadmin"]
_NAPP_LIVE = _NAPP + "test_register_approve_and_revoke_through_the_control_form"
_OIDC_LIVE = _PAR + "test_oidc_providers_are_added_and_disabled_never_deleted"
_ALIVE = _GC + "test_the_token_is_ciphertext_never_returned_and_its_lifecycle_is_audited"
_CONN = _GC + "test_connection_changes_are_validated_and_audited_by_field_name"
_WORKING = _GL + "test_a_working_connection_reports_both_checks"
_NOURL = [_GL + "test_no_url_is_a_typed_conflict", _GL + "test_an_unreachable_grafana_is_a_typed_result"]
_OFF = _GA + "test_module_off_answers_404_on_every_grafana_route"
_PLAT = _GA + "test_the_platform_grafana_is_superadmin_only"
_VIEW = _GA + "test_view_analytics_alone_views_but_never_manages"

# route -> (live nodes, closed_or_archived nodes); None for closed on a create route means N/A (nothing to close).
STATES = {
    ("admin-makerspace-pii-access", "POST"): ([_PII + "test_superadmin_opens_a_thirty_minute_window_with_audit"],
                                              [_PII + "test_a_second_window_on_the_same_space_conflicts"]),
    ("admin-makerspace-pii-access", "DELETE"): ([_PII + "test_close_is_audited_and_hides_pii_again"],
                                                [_PII + "test_expiry_is_closed_and_audited_on_the_next_read",
                                                 _PII + "test_only_the_opener_closes_a_window"]),
    ("admin-platform-ip-block-unblock", "POST"): (
        [_PAR + "test_lifting_an_automatic_block_deletes_it_and_audits"],
        [_NEW + "test_lifting_an_already_lifted_automatic_block_is_404_and_audits_once"]),
    ("admin-platform-ip-rule", "PATCH"): ([_IPR], _IPDEL),
    ("admin-platform-ip-rule", "DELETE"): ([_IPR], _IPDEL),
    ("admin-platform-ip-rules", "POST"): ([_IPR], None),
    ("admin-platform-native-app", "PATCH"): (
        [_NAPP_LIVE], [_NEW + "test_a_revoked_native_app_is_not_revoked_twice_and_an_unknown_id_is_404"]),
    ("admin-platform-native-apps", "POST"): ([_NAPP_LIVE], None),
    ("admin-platform-oidc-provider", "PATCH"): (
        [_OIDC_LIVE], [_NEW + "test_a_switched_off_provider_can_be_edited_and_switched_back_on_and_an_unknown_id_is_404"]),
    ("admin-platform-oidc-providers", "POST"): ([_OIDC_LIVE], None),
    ("auth-account-deletion", "POST"): (
        [_DEL + "test_stage_a_revokes_memberships_org_sessions_and_secrets_atomically"],
        [_DEL + "test_locked_restriction_becomes_blocker_with_refusal_audit"]),
    ("auth-account-restore-email", "POST"): (
        [_RM + "test_restore_requires_new_password_is_single_use_and_audited"],
        [_RM + "test_restore_refuses_exact_deadline_and_purge_fence"]),
    ("auth-account-restore-phone", "POST"): (
        [_RD + "test_phone_restore_requires_new_password_and_never_mints_a_session"],
        [_RD + "test_phone_restore_rechecks_identifier_authority_and_deadline"]),
    ("auth-account-restore-social-start", "POST"): (
        [_RN + "test_native_only_linked_provider_restore_requires_exact_app_and_fresh_token"],
        [_RN + "test_preflight_does_not_advertise_an_unusable_recovery_channel"]),
    ("auth-account-restore-social-complete", "POST"): (
        [_RN + "test_oidc_restore_verifies_exchanged_token_nonce_subject_and_auth_time"],
        [_RN + "test_native_only_linked_provider_restore_requires_exact_app_and_fresh_token"]),
    ("auth-account-merge-passkey-options", "POST"): (
        [_MP + "test_password_then_passkey_proves_the_other_account"],
        [_MP + "test_passkeys_turned_off_for_the_source_refuse_the_passkey_route"]),
    ("auth-login-code-resend", "POST"): (
        [_LR + "test_new_device_password_sign_in_needs_an_emailed_code"], [_LR + "test_resend_replaces_the_code_at_most_twice"]),
    ("auth-logout-all", "POST"): ([_LA + "test_logout_all_revokes_every_credential_and_push"],
                                  [_LA + "test_logout_all_rolls_back_when_audit_fails"]),
    ("admin-makerspace-grafana-connection", "PATCH"): ([_CONN], [_OFF, _GC + "test_invalid_connection_values_are_400"]),
    ("admin-platform-grafana-connection", "PATCH"): ([_CONN], [_GC + "test_invalid_connection_values_are_400"]),
    ("admin-makerspace-grafana-test", "POST"): ([_WORKING], _NOURL),
    ("admin-platform-grafana-test", "POST"): ([_WORKING], _NOURL),
    ("admin-makerspace-grafana-token", "POST"): ([_ALIVE], [_OFF, _GC + "test_invalid_tokens_are_400"]),
    ("admin-platform-grafana-token", "POST"): (
        [_GC + "test_the_platform_token_is_separate_from_every_space"], [_GC + "test_invalid_tokens_are_400"]),
    ("admin-makerspace-grafana-token", "DELETE"): ([_ALIVE], [_OFF]),
    ("admin-platform-grafana-token", "DELETE"): ([_GC + "test_the_platform_token_is_separate_from_every_space"], [_PLAT]),
    ("admin-makerspace-telemetry", "PATCH"): ([_WTC + "test_manager_atomic_update_and_safe_public_projection"],
                                              [_WTC + "test_module_off_and_foreign_space_are_not_visible"]),
    ("admin-platform-telemetry", "PATCH"): (
        [_TEL + "test_superadmin_platform_write_never_touches_a_space"],
        [_WTC + "test_invalid_stored_data_fails_closed_and_platform_is_separate"]),
}
ROLE_EXTRA = {
    ("admin-makerspace-grafana-connection", "PATCH"): [_VIEW],
    ("admin-makerspace-grafana-test", "POST"): [_VIEW],
    ("admin-makerspace-grafana-token", "POST"): [_VIEW],
    ("admin-makerspace-grafana-token", "DELETE"): [_VIEW],
    ("admin-platform-grafana-connection", "PATCH"): [_PLAT],
    ("admin-platform-grafana-test", "POST"): [_PLAT],
    ("admin-platform-grafana-token", "POST"): [_PLAT],
    ("admin-platform-grafana-token", "DELETE"): [_PLAT],
    ("admin-makerspace-telemetry", "PATCH"): [_WTC + "test_viewer_cannot_patch_and_inactive_account_is_refused"],
    ("admin-platform-telemetry", "PATCH"): [_TEL + "test_space_manager_cannot_read_or_write_another_space_or_the_platform"],
    ("admin-makerspace-pii-access", "POST"): [_PII + "test_staff_cannot_open_but_the_space_manager_sees_open_windows"],
    ("auth-account-deletion", "POST"): [_DEL + "test_nonmember_principals_refused_without_member_proof",
                                        _C + "test_reconciliation_route_boundaries.py::test_deletion_route_is_member_only_through_real_bearer_authentication"],
    ("auth-account-merge-passkey-options", "POST"): [_MP + "test_the_route_is_member_only_and_refused_to_claim_sessions"],
    ("auth-logout-all", "POST"): [_LA + "test_logout_all_requires_authentication"],
}
TENANCY_EXTRA = {
    ("admin-makerspace-telemetry", "PATCH"): [_TEL + "test_space_manager_cannot_read_or_write_another_space_or_the_platform"],
    ("admin-makerspace-grafana-connection", "PATCH"): [_GA + "test_a_stranger_gets_404"],
    ("auth-account-merge-passkey-options", "POST"): [
        "tests/accounts/test_flow_member_merge_intent_states.py::test_foreign_account_gets_404_and_anonymous_gets_401"],
}

# (route, method, roles, tenancy): the mechanical cells derived from the route's permission class and path.
ROLES_TENANCY = [
    ('accounts_nativeappregistration_mobile_readiness', '*', 'PUB', 'PUBT'),
    ('accounts_user_pii_reveal', '*', 'PUB', 'PUBT'),
    ('admin-api-client', 'DELETE', None, None),
    ('admin-api-client-rotate-secret', 'POST', None, None),
    ('admin-api-settings', 'PATCH', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-chat-template', 'DELETE', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-chat-template', 'PATCH', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-chat-templates', 'POST', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-email-log-retry', 'POST', None, 'FOREIGN'),
    ('admin-email-template-detail', 'PATCH', None, 'FOREIGN'),
    ('admin-email-template-preview', 'POST', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-email-template-reset', 'POST', None, 'FOREIGN'),
    ('admin-makerspace-grafana-connection', 'PATCH', 'ANON', 'SELF'),
    ('admin-makerspace-grafana-test', 'POST', 'ANON', 'SELF'),
    ('admin-makerspace-grafana-token', 'DELETE', 'ANON', 'SELF'),
    ('admin-makerspace-grafana-token', 'POST', 'ANON', 'SELF'),
    ('admin-makerspace-pii-access', 'DELETE', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-makerspace-pii-access', 'POST', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-makerspace-telemetry', 'PATCH', 'ANON', 'SELF'),
    ('admin-notification-destination-rotate-secret', 'POST', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-notification-recipient-rules', 'PUT', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-notification-recipients', 'PATCH', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-notification-rules', 'PATCH', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-organization-email-sender', 'PUT', None, None),
    ('admin-platform-attestation-settings', 'PATCH', 'ANON+MEMBER', 'GLOBAL'),
    ('admin-platform-chat-template', 'DELETE', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-platform-chat-template', 'PATCH', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-platform-chat-templates', 'POST', 'ANON+MEMBER', 'FOREIGN'),
    ('admin-platform-firebase-web-settings', 'PATCH', 'ANON+MEMBER', 'GLOBAL'),
    ('admin-platform-grafana-connection', 'PATCH', 'ANON', 'SELF'),
    ('admin-platform-grafana-test', 'POST', 'ANON', 'SELF'),
    ('admin-platform-grafana-token', 'DELETE', 'ANON', 'SELF'),
    ('admin-platform-grafana-token', 'POST', 'ANON', 'SELF'),
    ('admin-platform-ip-block-unblock', 'POST', 'ANON+MEMBER', None),
    ('admin-platform-ip-rule', 'DELETE', 'ANON+MEMBER', None),
    ('admin-platform-ip-rule', 'PATCH', 'ANON+MEMBER', None),
    ('admin-platform-ip-rules', 'POST', 'ANON+MEMBER', 'GLOBAL'),
    ('admin-platform-login-methods', 'PATCH', 'ANON+MEMBER', 'GLOBAL'),
    ('admin-platform-native-app', 'PATCH', 'ANON+MEMBER', None),
    ('admin-platform-native-apps', 'POST', 'ANON+MEMBER', 'GLOBAL'),
    ('admin-platform-oidc-provider', 'PATCH', 'ANON+MEMBER', None),
    ('admin-platform-oidc-providers', 'POST', 'ANON+MEMBER', 'GLOBAL'),
    ('admin-platform-push-settings', 'PATCH', 'ANON+MEMBER', 'GLOBAL'),
    ('admin-platform-push-settings-test', 'POST', 'ANON+MEMBER', 'GLOBAL'),
    ('admin-platform-sms-settings', 'PATCH', 'ANON+MEMBER', 'GLOBAL'),
    ('admin-platform-sms-settings-test', 'POST', 'ANON+MEMBER', 'GLOBAL'),
    ('admin-platform-telemetry', 'PATCH', 'ANON', 'SELF'),
    ('admin-platform-whatsapp-settings', 'PATCH', 'ANON+MEMBER', 'GLOBAL'),
    ('admin-platform-whatsapp-settings-test', 'POST', 'ANON+MEMBER', 'GLOBAL'),
    ('auth-access-token-revoke', 'DELETE', 'ANON', None),
    ('auth-account-deletion', 'POST', 'ANON', 'SELF'),
    ('auth-account-merge-passkey-options', 'POST', 'PUB', 'PUBT'),
    ('auth-account-restore-email', 'POST', 'PUB', 'PUBT'),
    ('auth-account-restore-phone', 'POST', 'PUB', 'PUBT'),
    ('auth-account-restore-social-complete', 'POST', 'PUB', 'PUBT'),
    ('auth-account-restore-social-start', 'POST', 'PUB', 'PUBT'),
    ('auth-change-password', 'POST', 'ANON', 'SELF'),
    ('auth-connected-app-revoke', 'DELETE', 'ANON', None),
    ('auth-email-verification-resend', 'POST', 'ANON', 'SELF'),
    ('auth-forgot-password', 'POST', 'PUB', 'PUBT'),
    ('auth-login-code-resend', 'POST', 'PUB', 'PUBT'),
    ('auth-logout', 'POST', 'PUB', 'PUBT'),
    ('auth-logout-all', 'POST', 'ANON', 'SELF'),
    ('auth-me', 'PATCH', 'ANON', 'SELF'),
    ('auth-mfa-confirm', 'POST', 'PUB', 'PUBT'),
    ('auth-mfa-enroll', 'POST', 'PUB', 'PUBT'),
    ('auth-mfa-passkey-options', 'POST', 'PUB', 'PUBT'),
    ('auth-oauth-consent', 'POST', 'ANON', 'SELF'),
    ('auth-refresh', 'POST', 'PUB', 'PUBT'),
    ('auth-security-alerts-not-me', 'POST', 'PUB', 'PUBT'),
    ('authorize', '*', 'PUB', 'PUBT'),
    ('contract-endpoint-revoke', 'DELETE', 'ANON', None),
    ('contract-endpoint-start', 'POST', 'ANON', 'SELF'),
    ('contract-endpoint-verify', 'POST', 'ANON', None),
    ('contract-preferences', 'PUT', 'ANON', 'SELF'),
    ('contract-test', 'POST', 'ANON', 'SELF'),
    ('control-mfa', '*', 'PUB', 'PUBT'),
    ('control-reauthentication', '*', 'PUB', 'PUBT'),
    ('delivery-log-retry', 'POST', None, 'FOREIGN'),
    ('delivery-test', 'POST', 'ANON+MEMBER', 'FOREIGN'),
    ('device-logout', 'POST', 'ANON', 'SELF'),
    ('device-passkey-login', 'POST', 'PUB', 'PUBT'),
    ('device-passkey-options', 'POST', 'PUB', 'PUBT'),
    ('device-refresh', 'POST', 'PUB', 'PUBT'),
    ('device-staff-grant', 'POST', 'ANON', 'SELF'),
    ('email-suppression-delete', 'DELETE', None, 'FOREIGN'),
    ('email-suppression-list', 'POST', 'ANON+MEMBER', 'FOREIGN'),
    ('introspect', '*', 'PUB', 'PUBT'),
    ('member-account-profile', 'PATCH', 'ANON', 'SELF'),
    ('member-profile-photo', 'DELETE', 'ANON', 'SELF'),
    ('member-profile-photo', 'POST', 'ANON', 'SELF'),
    ('member-profile-photo', 'PUT', 'ANON', 'SELF'),
    ('member-saved-detail-detail', 'DELETE', 'ANON', None),
    ('member-saved-detail-detail', 'PUT', 'ANON', None),
    ('member-saved-details-export-create', 'POST', 'ANON', 'SELF'),
    ('member-saved-details-prefill', 'POST', 'ANON', 'SELF'),
    ('member-saved-resume-complete', 'POST', 'ANON', None),
    ('member-saved-resume-create', 'POST', 'ANON', 'SELF'),
    ('member-saved-resume-detail', 'DELETE', 'ANON', None),
    ('messaging-meta', 'POST', 'PUB', 'PUBT'),
    ('messaging-meta-platform', 'POST', 'PUB', 'PUBT'),
    ('messaging-settings', 'PATCH', 'ANON', 'SELF'),
    ('messaging-test', 'POST', 'ANON', 'SELF'),
    ('messaging-twilio-inbound', 'POST', 'PUB', 'PUBT'),
    ('messaging-twilio-platform-inbound', 'POST', 'PUB', 'PUBT'),
    ('messaging-twilio-platform-status', 'POST', 'PUB', 'PUBT'),
    ('messaging-twilio-status', 'POST', 'PUB', 'PUBT'),
    ('notification-discord-inbound', 'POST', 'PUB', 'PUBT'),
    ('notification-discord-install', 'POST', 'ANON', 'SELF'),
    ('notification-discord-oauth', 'POST', 'PUB', 'PUBT'),
    ('notification-mattermost-inbound', 'POST', 'PUB', 'PUBT'),
    ('notification-mattermost-install', 'POST', 'ANON', 'SELF'),
    ('notification-mattermost-oauth', 'POST', 'PUB', 'PUBT'),
    ('notification-slack-inbound', 'POST', 'PUB', 'PUBT'),
    ('notification-slack-install', 'POST', 'ANON', 'SELF'),
    ('notification-slack-oauth', 'POST', 'PUB', 'PUBT'),
    ('notification-timing-policy', 'PATCH', 'ANON', 'SELF'),
    ('reminder-messaging', 'PATCH', 'ANON', 'SELF'),
    ('reminder-messaging-preview', 'POST', 'ANON', 'SELF'),
    ('revoke-token', '*', 'PUB', 'PUBT'),
    ('social-apple', 'POST', 'PUB', 'PUBT'),
    ('social-github-browser-callback', 'POST', 'PUB', 'PUBT'),
    ('social-github-device', 'POST', 'PUB', 'PUBT'),
    ('social-google', 'POST', 'PUB', 'PUBT'),
    ('social-hosted-exchange', 'POST', 'PUB', 'PUBT'),
    ('social-hosted-link', 'POST', 'ANON', None),
    ('social-nonce', 'POST', 'PUB', 'PUBT'),
    ('social-oidc', 'POST', 'PUB', 'PUBT'),
    ('social-oidc-link-start', 'POST', 'ANON', None),
    ('social-provider-detail', 'DELETE', 'ANON', None),
    ('telegram-test-alert', 'POST', 'ANON', 'SELF'),
    ('token', '*', 'PUB', 'PUBT'),
    ('whatsapp-meta-webhook', 'POST', 'PUB', 'PUBT'),
    ('whatsapp-template-list', 'POST', 'ANON', 'SELF'),
    ('whatsapp-twilio-inbound', 'POST', 'PUB', 'PUBT'),
    ('whatsapp-twilio-status', 'POST', 'PUB', 'PUBT'),
    ('whatsapp-twilio-template-refresh', 'POST', 'ANON', 'SELF'),
]
