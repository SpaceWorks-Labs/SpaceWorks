"""Edit-flow registry for the `apiclients` module (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-oauth-app", "PATCH"): E(
        "OAuthApp",
        states={"active": ["tests/apiclients/test_flow_member_oauth_app_states.py::test_switching_the_app_off_stops_a_live_token_and_switching_it_on_revives_it"],
                "inactive": ["tests/apiclients/test_flow_member_oauth_app_states.py::test_switching_the_app_off_stops_a_live_token_and_switching_it_on_revives_it"],
                "has_connections": ["tests/apiclients/test_flow_member_oauth_app_states.py::test_narrowing_the_apps_scopes_shrinks_a_live_token_without_revoking_the_consent"]},
        roles=["tests/apiclients/test_flow_member_oauth_app_states.py::test_only_a_manager_may_edit_or_delete_and_anonymous_is_401_and_nothing_changes"],
        tenancy=["tests/apiclients/test_oauth_management_edges_cx6.py::test_another_tenants_manager_cannot_list_change_or_delete_apps"]),
    ("admin-oauth-app", "DELETE"): E(
        "OAuthApp",
        states={"active": ["tests/apiclients/test_oauth_management_edges_cx6.py::test_list_update_and_delete_never_reveal_the_confidential_secret"],
                "inactive": ["tests/apiclients/test_flow_member_oauth_app_states.py::test_switching_the_app_off_stops_a_live_token_and_switching_it_on_revives_it"],
                "has_connections": ["tests/apiclients/test_flow_member_oauth_app_states.py::test_deleting_the_app_ends_every_connection_and_removes_its_consents"]},
        roles=["tests/apiclients/test_flow_member_oauth_app_states.py::test_only_a_manager_may_edit_or_delete_and_anonymous_is_401_and_nothing_changes"],
        tenancy=["tests/apiclients/test_oauth_management_edges_cx6.py::test_another_tenants_manager_cannot_list_change_or_delete_apps"]),
    ("admin-oauth-apps", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/accounts/test_account_obligation_writers.py::test_event_registration_paths_refuse_archived_owner", "tests/events/programme/certificates/test_certificate_render_races.py::test_expired_render_claim_can_be_recovered_without_old_worker_activating_or_failing_new_claim", "tests/events/programme/credentials/test_credentials.py::test_missing_keys_fail_closed_before_adoption_or_audit"], "live": ["tests/accounts/test_flow_member_passkey_phone_cells.py::test_a_foreign_passkey_id_is_404_for_rename_and_remove_and_changes_nothing", "tests/accounts/test_flow_member_passkey_phone_cells.py::test_anonymous_cannot_rename_or_remove_a_passkey", "tests/accounts/test_flow_member_passkey_phone_cells.py::test_rename_and_remove_need_recent_reauthentication"]},
        roles=["tests/accounts/test_flow_member_passkey_phone_cells.py::test_anonymous_cannot_rename_or_remove_a_passkey", "tests/accounts/test_passkey_rp_id.py::test_staff_cannot_remove_their_last_factor_but_members_can", "tests/api_r2/test_person_credentials.py::test_app_cannot_ask_for_unregistered_scopes_and_switched_off_apps_stop"],
        tenancy=["tests/accounts/test_flow_member_passkey_phone_cells.py::test_a_foreign_passkey_id_is_404_for_rename_and_remove_and_changes_nothing", "tests/apiclients/test_oauth_management_edges_cx6.py::test_another_tenants_manager_cannot_list_change_or_delete_apps", "tests/events/test_event_badges.py::test_badge_endpoints_enforce_tenant_rbac_and_module_on_off"],
    ),
    ("auth-access-token-revoke", "DELETE"): E(
        "generic",
        states={"closed_or_archived": ["tests/api_r2/test_person_credentials.py::test_revoked_and_expired_tokens_are_refused"]},
    ),
    ("auth-access-tokens", "POST"): E(
        "generic",
        states={"live": ["tests/api_r2/test_person_credentials.py::test_expiry_is_bounded", "tests/api_r2/test_person_credentials.py::test_platform_accounts_cannot_hold_tokens", "tests/api_r2/test_person_credentials.py::test_staff_scope_needs_a_space_where_the_person_holds_a_role"], "closed_or_archived": ["tests/api_r2/test_person_credentials.py::test_revoked_and_expired_tokens_are_refused", "tests/l5_local/test_pay_links.py::test_links_refuse_charges_with_an_account_and_expired_links_are_dead", "tests/parity_0120/bg_eraser/test_photo_batch.py::test_cancel_deletes_the_uploaded_files"]},
        roles=["tests/api_r2/test_person_credentials.py::test_platform_accounts_cannot_hold_tokens", "tests/api_r2/test_person_credentials.py::test_staff_scope_needs_a_space_where_the_person_holds_a_role", "tests/integrations/test_flow_member_destination_states.py::test_roles_and_tenancy_for_destination_edits"],
        tenancy=["tests/integrations/test_flow_member_destination_states.py::test_roles_and_tenancy_for_destination_edits", "tests/parity_0120/bg_eraser/test_photo_batch.py::test_rbac_and_tenant_scoping", "tests/parity_0120/card_engine/test_templates_api.py::test_another_space_gets_404_a_plain_member_404_and_staff_without_the_actions_403"],
    ),
    ("auth-connected-app-revoke", "DELETE"): E(
        "generic",
        states={"live": ["tests/api_r2/test_person_credentials.py::test_authorization_code_pkce_flow_consent_use_rotation_and_disconnect", "tests/apiclients/test_oauth_management_edges_cx6.py::test_disconnect_is_owner_scoped_and_replay_emits_no_second_audit"]},
    ),
    ("auth-oauth-consent", "POST"): E(
        "generic",
        states={"live": ["tests/api_r2/test_person_credentials.py::test_authorization_code_pkce_flow_consent_use_rotation_and_disconnect", "tests/api_r2/test_person_credentials.py::test_denied_consent_returns_access_denied_to_the_app", "tests/apiclients/test_item18_new_routes_bearer.py::test_bearer_token_cannot_move_a_shop_pickup_but_keeps_the_desk_actions"]},
        roles=["tests/api_r2/test_person_credentials.py::test_denied_consent_returns_access_denied_to_the_app", "tests/apiclients/test_item18_new_routes_bearer.py::test_bearer_token_cannot_move_a_shop_pickup_but_keeps_the_desk_actions", "tests/apiclients/test_item18_new_routes_bearer.py::test_bearer_tokens_cannot_make_linked_writes_but_keep_ordinary_reads"],
    ),
    ("authorize", "*"): E(
        "generic",
    ),
    ("command", "api_client_enforcement_report"): E(
        "Command",
        seen=["tests/test_apiclient_enforcement_staging.py::test_enforcement_report_names_legacy_client"],
    ),
    ("control-action", "apiclients.apikeyrequest.approve_and_issue"): E(
        "AdminAction",
    ),
    ("control-action", "apiclients.apikeyrequest.reject_selected"): E(
        "AdminAction",
        seen=["tests/hosting_requests/test_control_admin.py::test_accept_and_reject_route_through_the_workflow", "tests/test_hardware_admin_actions.py::test_the_bulk_accept_and_reject_actions_no_longer_exist", "tests/test_subdomain_approval.py::test_reject_records_decision_without_provisioning_domain", "tests/test_subdomain_approval.py::test_resolution_succeeds_when_requester_has_no_email"],
    ),
    ("introspect", "*"): E(
        "generic",
    ),
    ("revoke-token", "*"): E(
        "generic",
    ),
    ("token", "*"): E(
        "generic",
        states={"live": ["tests/api_r2/test_person_credentials.py::test_authorization_code_pkce_flow_consent_use_rotation_and_disconnect", "tests/apiclients/test_item18_new_routes_bearer.py::test_bearer_token_cannot_move_a_shop_pickup_but_keeps_the_desk_actions", "tests/apiclients/test_item18_new_routes_bearer.py::test_bearer_tokens_cannot_make_linked_writes_but_keep_ordinary_reads"]},
        roles=["tests/apiclients/test_item18_new_routes_bearer.py::test_bearer_token_cannot_move_a_shop_pickup_but_keeps_the_desk_actions", "tests/apiclients/test_item18_new_routes_bearer.py::test_bearer_tokens_cannot_make_linked_writes_but_keep_ordinary_reads", "tests/fixed_roles/test_api_area_scoping_0120_fixes.py::test_delegated_credentials_read_no_event_payout_money"],
    ),
}


# GAP-MEMBER2 promotion of its seeded routes (decisions 1150, 1172).
from .member_gap_gmem import apply as _apply_gmem  # noqa: E402

_apply_gmem(EDIT_FLOW_MATRIX)
