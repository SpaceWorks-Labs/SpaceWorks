"""Evidence for GAP-MEMBER2C (decisions 1169, 1174), merged into ``member_gap_gm2b_data.EVIDENCE``: every node id is a test
that drives the route. Merge-only: ``member_gap_gm2b._fill`` writes a cell only while it is still UNCOVERED.
"""
from __future__ import annotations

_A, _AD, _I = "tests/accounts/", "tests/admin_api/", "tests/integrations/"
_SD = _A + "saved_details/test_http_gm2c.py::"
_PRO = _A + "test_member_profile_gm2c.py::"
_AUTH = _A + "test_auth_closed_gm2c.py::"
_PII = _A + "test_pii_reveal_gm2c.py::"
_PLAT = _I + "test_platform_settings_gm2c.py::"
_ROLES = _I + "test_delivery_roles_gm2c.py::"
_EML = _AD + "test_email_routes_gm2c.py::"
_TPL = "tests/test_email_templates_api.py::"
_ASYNC = "tests/test_email_async.py::"
_CHAT = _I + "test_chat_templates_gm2c.py::"
_SOC = _AUTH + "test_a_provider_the_deployment_does_not_offer_is_the_typed_404_social_unavailable"
_CON = _I + "test_contract_gm2c.py::"
_WH = "tests/messaging/test_space_webhooks_gm2c.py::"
_CM = "tests/messaging/test_closed_modules_gm2c.py::"
_NAT = _A + "test_native_passkeys_0120.py::"
_LOGOUT = "tests/stage4/test_s4c_logout.py::"

_DETAIL = _SD + "test_a_detail_is_saved_deleted_and_saved_again_by_version_and_a_stale_version_is_409"
_RESUME = _SD + "test_a_resume_is_created_completed_and_deleted_and_a_second_complete_is_409"
_FOREIGN = _SD + "test_a_foreign_resume_answers_complete_and_delete_exactly_like_an_unknown_one"
_PREFILL = _SD + "test_prefill_returns_the_frozen_bootstrap_response_and_export_creates_one_job_and_refuses_a_second"
_CLOSED = _SD + "test_a_restricted_owner_is_refused_403_on_every_saved_details_write_and_nothing_is_written"
_PHOTO = _PRO + "test_the_photo_routes_refuse_a_platform_account_with_403_and_change_nothing"
_PLATFORM_ROLES = _PLAT + "test_anonymous_staff_and_a_stale_superadmin_are_refused_and_nothing_is_written"
_PUSH_LIVE = _PLAT + "test_each_platform_edit_stores_the_fields_sent_and_audits_once"
_NOTIFY = _AD + "test_notification_closed_gm2c.py::test_an_archived_space_refuses_every_notification_write_and_writes_nothing"


def _s(live=None, closed=None, **extra):
    states = {}
    if live:
        states["live"] = live
    if closed:
        states["closed_or_archived"] = closed
    return {"states": states, **extra}


EVIDENCE_2C = {
    ("accounts_nativeappregistration_mobile_readiness", "*"): {
        "states": {"live": [_A + "test_mobile_readiness_m1e.py::test_api_superadmin_only_and_control_page_reuses_builder_without_read_audit"]},
        "na": {"closed_or_archived": "A read-only diagnostic page over configuration (GET only, POST is 405); it edits no object, "
                                     "so it has no closed state. Who may open it is covered by test_control_readiness_is_not_accessible_to_staff_or_anonymous_users."}},
    ("accounts_user_pii_reveal", "*"): _s(closed=[_PII + "test_a_second_reveal_while_the_window_is_open_opens_no_second_grant",
                                                   _PII + "test_revealing_a_platform_account_or_a_missing_person_opens_no_grant"]),
    ("auth-email-verification-resend", "POST"): _s(closed=[_AUTH + "test_resending_to_a_verified_address_is_the_generic_acknowledgement_and_issues_nothing"]),
    ("auth-logout", "POST"): _s(closed=[_LOGOUT + "test_logout_always_clears_only_the_selected_context"]),
    ("auth-me", "PATCH"): _s(closed=[_AUTH + "test_the_language_patch_works_once_and_the_same_token_is_401_account_suspended_after_suspension"]),
    ("auth-mfa-passkey-options", "POST"): _s(closed=[_AUTH + "test_the_passkey_second_factor_options_for_a_challenge_never_issued_are_400_passkey_failed"]),
    ("device-logout", "POST"): _s(closed=[_LOGOUT + "test_device_logout_ignores_refresh_validity_and_keeps_browser_sessions"]),
    ("device-passkey-login", "POST"): _s(closed=[_NAT + "test_native_sign_in_refuses_an_assertion_made_for_another_origin"]),
    ("device-passkey-options", "POST"): _s(closed=[_NAT + "test_native_passkeys_follow_the_platform_switch",
                                                    _NAT + "test_native_sign_in_needs_a_live_attestation_challenge"]),
    ("device-staff-grant", "POST"): _s(closed=[_A + "test_device_staff_grants.py::test_step_up_refused_without_staff_role"]),
    ("member-account-profile", "PATCH"): _s(
        live=[_PRO + "test_patching_the_profile_changes_only_the_named_fields_and_audits_their_names_once"],
        closed=[_PRO + "test_the_profile_patch_is_closed_exactly_for_a_restricted_account_a_revoked_membership_and_a_switched_off_space"]),
    ("member-profile-photo", "POST"): _s(closed=[_PHOTO]),
    ("member-profile-photo", "PUT"): _s(closed=[_PHOTO]),
    ("member-profile-photo", "DELETE"): _s(closed=[_PHOTO, _PRO + "test_removing_a_photo_that_is_already_gone_is_200_without_a_second_audit_row"]),
    ("member-saved-detail-detail", "PUT"): _s([_DETAIL], [_DETAIL, _CLOSED], tenancy=[_DETAIL]),
    ("member-saved-detail-detail", "DELETE"): _s([_DETAIL], [_DETAIL, _CLOSED], tenancy=[_DETAIL]),
    ("member-saved-details-export-create", "POST"): _s(closed=[_PREFILL, _CLOSED]),
    ("member-saved-details-prefill", "POST"): _s([_PREFILL], [_CLOSED]),
    ("member-saved-resume-create", "POST"): _s([_RESUME], [_CLOSED]),
    ("member-saved-resume-complete", "POST"): _s([_RESUME], [_RESUME, _CLOSED], tenancy=[_FOREIGN]),
    ("member-saved-resume-detail", "DELETE"): _s([_RESUME], [_RESUME, _CLOSED], tenancy=[_FOREIGN]),
    ("admin-platform-push-settings", "PATCH"): _s([_PUSH_LIVE], [_PLATFORM_ROLES]),
    ("admin-platform-attestation-settings", "PATCH"): _s([_PUSH_LIVE], [_PLATFORM_ROLES]),
    ("admin-platform-whatsapp-settings", "PATCH"): _s(closed=[_PLATFORM_ROLES]),
    ("admin-platform-login-methods", "PATCH"): _s(closed=[_PLATFORM_ROLES]),
    ("admin-platform-firebase-web-settings", "PATCH"): _s(
        [_PLAT + "test_the_firebase_web_config_needs_the_push_credential_project_and_null_clears_it"], [_PLATFORM_ROLES]),
    ("delivery-log-retry", "POST"): {"roles": [_ROLES + "test_delivery_log_retry_refuses_every_wrong_role_and_changes_nothing"]},
    ("email-suppression-delete", "DELETE"): {
        "states": {"closed_or_archived": [_ROLES + "test_suppression_delete_refuses_every_wrong_role_and_a_second_delete_is_404"]},
        "roles": [_ROLES + "test_suppression_delete_refuses_every_wrong_role_and_a_second_delete_is_404"]},
    ("admin-email-log-retry", "POST"): _s(
        [_ASYNC + "test_retry_endpoint_reenqueues_failed_log"], [_ASYNC + "test_retry_endpoint_rejects_non_failed_and_redacted_logs"],
        roles=[_EML + "test_email_log_retry_refuses_anonymous_and_a_plain_member_and_changes_nothing"]),
    ("admin-email-template-preview", "POST"): {
        "states": {"live": [_TPL + "test_preview_renders_draft_without_persisting"]},
        "na": {"closed_or_archived": "Preview renders a draft and persists nothing, so the template has no closed state here; an "
                                     "out-of-scope or switched-off stream is refused by the same resolver as the editor."}},
    ("admin-email-template-reset", "POST"): _s(
        [_TPL + "test_patch_validation_override_get_and_reset"],
        [_EML + "test_a_template_already_reset_resets_again_to_the_built_in_default_and_leaves_no_row"],
        roles=[_EML + "test_template_reset_is_refused_to_a_role_without_the_stream_and_to_anonymous_and_a_plain_member"]),
    ("admin-platform-chat-templates", "POST"): _s([_CHAT + "test_the_superadmin_adds_changes_and_removes_a_template_and_a_removed_one_is_404"],
                                                  [_CHAT + "test_the_superadmin_adds_changes_and_removes_a_template_and_a_removed_one_is_404"]),
    ("admin-platform-chat-template", "PATCH"): _s([_CHAT + "test_the_superadmin_adds_changes_and_removes_a_template_and_a_removed_one_is_404"],
                                                  [_CHAT + "test_the_superadmin_adds_changes_and_removes_a_template_and_a_removed_one_is_404"]),
    ("admin-platform-chat-template", "DELETE"): _s([_CHAT + "test_the_superadmin_adds_changes_and_removes_a_template_and_a_removed_one_is_404"],
                                                   [_CHAT + "test_the_superadmin_adds_changes_and_removes_a_template_and_a_removed_one_is_404"]),
    ("admin-chat-templates", "POST"): _s(closed=[_CHAT + "test_a_space_manager_is_refused_on_the_superadmin_path_and_an_archived_space_refuses_its_own_manager"]),
    ("admin-chat-template", "DELETE"): _s(closed=[_CHAT + "test_a_space_manager_is_refused_on_the_superadmin_path_and_an_archived_space_refuses_its_own_manager"]),
    ("control-mfa", "*"): _s(closed=[_A + "test_control_gates_gm2c.py::test_the_mfa_gate_refuses_a_superadmin_who_must_change_the_password_and_an_ordinary_member"]),
    ("control-reauthentication", "*"): _s(closed=[_A + "test_control_gates_gm2c.py::test_the_reauth_gate_redirects_an_unverified_session_and_the_anonymous_visitor_and_a_wrong_password_proves_nothing"]),
    ("social-google", "POST"): _s(closed=[_SOC]),
    ("social-apple", "POST"): _s(closed=[_SOC]),
    ("social-oidc", "POST"): _s(closed=[_A + "test_oidc_social_login_route.py::test_an_unconfigured_provider_is_the_typed_404_social_unavailable"]),
    ("social-nonce", "POST"): _s(closed=[_A + "test_social_auth.py::test_unconfigured_social_auth_is_hidden_and_provider_route_is_404"]),
    ("social-oidc-link-start", "POST"): _s(closed=[_A + "test_social_link_browser.py::test_unknown_oidc_provider_is_404"]),
    ("social-provider-detail", "DELETE"): _s(closed=[_A + "test_oidc_unlink.py::test_unknown_or_unlinked_providers_are_still_404"]),
    ("contract-endpoint-revoke", "DELETE"): _s(closed=[_CON + "test_revoking_an_endpoint_twice_is_200_both_times_and_keeps_the_first_stamp"],
                                               tenancy=["tests/notifications_contract/test_api.py::test_members_can_choose_multiple_channels_and_revoke_only_their_endpoint"]),
    ("contract-endpoint-start", "POST"): _s(closed=[_CON + "test_starting_a_channel_the_space_never_configured_is_404_and_creates_no_challenge"]),
    ("contract-endpoint-verify", "POST"): _s(closed=[_CON + "test_another_members_challenge_answers_verify_exactly_like_an_unknown_one"],
                                             tenancy=[_CON + "test_another_members_challenge_answers_verify_exactly_like_an_unknown_one"]),
    ("contract-preferences", "PUT"): _s(closed=["tests/p3_review6/test_preferences.py::test_unavailable_selection_still_rejects_without_erasing_preferences"]),
    ("contract-test", "POST"): _s([_CON + "test_the_manager_test_of_an_enabled_channel_reaches_the_provider_once_and_audits_it"], closed=[_CON + "test_the_manager_test_of_a_switched_off_channel_is_404_and_audits_nothing"]),
    ("admin-organization-email-sender", "PUT"): _s(
        closed=[_I + "test_org_sender_gm2c.py::test_a_switched_off_organisation_no_longer_takes_the_edit_from_its_own_admin"],
        roles=[_I + "test_org_sender_gm2c.py::test_the_sender_edit_refuses_each_wrong_role_and_stores_nothing"],
        tenancy=[_I + "test_org_sender_gm2c.py::test_the_sender_edit_refuses_each_wrong_role_and_stores_nothing"]),
    ("messaging-twilio-status", "POST"): _s([_WH + "test_a_space_with_its_own_twilio_sender_takes_its_signed_status_and_inbound_callbacks"],
                                            [_WH + "test_the_twilio_callbacks_are_refused_without_a_sender_for_another_space_and_with_a_wrong_secret"]),
    ("messaging-twilio-inbound", "POST"): _s([_WH + "test_a_space_with_its_own_twilio_sender_takes_its_signed_status_and_inbound_callbacks"],
                                             [_WH + "test_the_twilio_callbacks_are_refused_without_a_sender_for_another_space_and_with_a_wrong_secret"]),
    ("messaging-meta", "POST"): _s([_WH + "test_a_space_with_its_own_meta_sender_takes_its_signed_callback_and_refuses_a_wrong_secret"],
                                   [_WH + "test_a_space_with_its_own_meta_sender_takes_its_signed_callback_and_refuses_a_wrong_secret"]),
    ("reminder-messaging-preview", "POST"): _s(closed=[_CM + "test_a_switched_off_module_is_the_typed_404_and_writes_nothing"]),
    ("messaging-settings", "PATCH"): _s(closed=[_CM + "test_a_switched_off_module_is_the_typed_404_and_writes_nothing",
                                                "tests/messaging/test_api_m1h.py::test_settings_secrets_are_write_only_and_reauthentication_is_required"]),
    ("notification-timing-policy", "PATCH"): _s(closed=[_CM + "test_a_switched_off_module_is_the_typed_404_and_writes_nothing"]),
    ("telegram-test-alert", "POST"): _s(closed=[_CM + "test_the_telegram_test_alert_is_the_typed_404_when_the_telegram_module_is_off"]),
    ("admin-notification-recipients", "PATCH"): _s(closed=[_NOTIFY]),
    ("admin-notification-rules", "PATCH"): _s(closed=[_NOTIFY]),
    ("admin-notification-recipient-rules", "PUT"): _s(closed=[_NOTIFY]),
    ("admin-notification-destination-rotate-secret", "POST"): _s(closed=[_NOTIFY]),
}
