"""Edit-flow registry for the `presence` module (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-anthias-player", "DELETE"): E(
        "generic",
        states={"live": ["tests/presence/test_anthias_routes_cx11b_g6.py::test_anthias_route_persists_exact_effect_and_never_contacts_foreign_player"], "closed_or_archived": ["tests/presence/test_display_states_gmach3.py::test_every_route_on_a_deleted_anthias_player_is_the_same_404_and_the_foreign_player_is_untouched"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-anthias-player-DELETE]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-anthias-player", "PATCH"): E(
        "generic",
        states={"live": ["tests/presence/test_anthias_routes_cx11b_g6.py::test_anthias_route_persists_exact_effect_and_never_contacts_foreign_player"], "closed_or_archived": ["tests/presence/test_display_states_gmach3.py::test_every_route_on_a_deleted_anthias_player_is_the_same_404_and_the_foreign_player_is_untouched"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-anthias-player-PATCH]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-anthias-player-sync", "POST"): E(
        "generic",
        states={"live": ["tests/presence/test_anthias_routes_cx11b_g6.py::test_anthias_route_persists_exact_effect_and_never_contacts_foreign_player"], "closed_or_archived": ["tests/presence/test_display_states_gmach3.py::test_every_route_on_a_deleted_anthias_player_is_the_same_404_and_the_foreign_player_is_untouched"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-anthias-player-sync-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-anthias-player-test", "POST"): E(
        "generic",
        states={"live": ["tests/presence/test_anthias_routes_cx11b_g6.py::test_anthias_route_persists_exact_effect_and_never_contacts_foreign_player"], "closed_or_archived": ["tests/presence/test_display_states_gmach3.py::test_every_route_on_a_deleted_anthias_player_is_the_same_404_and_the_foreign_player_is_untouched"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-anthias-player-test-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-anthias-players", "POST"): E(
        "generic",
        states={"live": ["tests/presence/test_anthias_routes_cx11b_g6.py::test_anthias_route_persists_exact_effect_and_never_contacts_foreign_player"], "closed_or_archived": ["tests/presence/test_display_states_gmach3.py::test_creating_an_eleventh_anthias_player_is_the_typed_409_and_adds_nothing"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-anthias-players-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-presence-display-detail", "DELETE"): E(
        "generic",
        states={"live": ["tests/presence/test_cross_audit_display_creators_cx9_wp4.py::test_unpaired_display_revokes_old_secret_and_releases_just_one_slot", "tests/presence/test_display_admin_routes_cx11b_g6.py::test_display_command_effect_audit_and_standing_survive_switch"], "closed_or_archived": ["tests/presence/test_display_states_gmach3.py::test_unpairing_a_screen_once_works_and_every_route_on_the_unpaired_screen_is_the_same_404"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-presence-display-detail-DELETE]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-presence-display-detail", "PATCH"): E(
        "generic",
        states={"live": ["tests/presence/test_display_switches_cx11b_p1.py::test_display_switches_keep_the_same_screen_and_player", "tests/presence/test_display_admin_routes_cx11b_g6.py::test_display_command_effect_audit_and_standing_survive_switch"], "closed_or_archived": ["tests/presence/test_display_states_gmach3.py::test_unpairing_a_screen_once_works_and_every_route_on_the_unpaired_screen_is_the_same_404"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-presence-display-detail-PATCH]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-presence-display-link", "POST"): E(
        "generic",
        states={"live": ["tests/presence/test_display_admin_routes_cx11b_g6.py::test_display_command_effect_audit_and_standing_survive_switch"], "closed_or_archived": ["tests/presence/test_display_states_gmach3.py::test_claiming_a_code_that_is_not_waiting_is_the_typed_404_and_audits_the_failed_claim"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-presence-display-link-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-presence-display-players", "PUT"): E(
        "generic",
        states={"live": ["tests/presence/test_display_admin_routes_cx11b_g6.py::test_display_command_effect_audit_and_standing_survive_switch"], "closed_or_archived": ["tests/presence/test_display_states_gmach3.py::test_unpairing_a_screen_once_works_and_every_route_on_the_unpaired_screen_is_the_same_404"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-presence-display-players-PUT]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-presence-display-rotate", "POST"): E(
        "generic",
        states={"live": ["tests/presence/test_display_admin_routes_cx11b_g6.py::test_display_command_effect_audit_and_standing_survive_switch"], "closed_or_archived": ["tests/presence/test_display_states_gmach3.py::test_unpairing_a_screen_once_works_and_every_route_on_the_unpaired_screen_is_the_same_404"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-presence-display-rotate-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-presence-displays", "POST"): E(
        "generic",
        states={"live": ["tests/parity_0120/space_display/test_public_feed.py::test_display_state_matches_logged_out_view", "tests/presence/test_display_admin_routes_cx11b_g6.py::test_display_command_effect_audit_and_standing_survive_switch"], "closed_or_archived": ["tests/presence/test_display_states_gmach3.py::test_claiming_a_code_that_is_not_waiting_is_the_typed_404_and_audits_the_failed_claim"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-presence-displays-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-presence-end", "POST"): E(
        "generic",
        states={"live": ["tests/presence/test_presence_role_conditions_246.py::test_checking_in_twice_keeps_one_live_session_and_checking_out_twice_is_404"], "closed_or_archived": ["tests/presence/test_presence_role_conditions_246.py::test_checking_in_twice_keeps_one_live_session_and_checking_out_twice_is_404"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-presence-end-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-presence-now-config", "PUT"): E(
        "generic",
        states={"live": ["tests/presence/test_presence_states_gmach3.py::test_now_config_put_live_saves_and_audits_once_and_a_duplicate_section_is_the_typed_400"], "closed_or_archived": ["tests/presence/test_presence_states_gmach3.py::test_now_config_put_and_privacy_patch_with_the_module_off_are_404_and_write_nothing"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-presence-now-config-PUT]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-presence-privacy", "PATCH"): E(
        "generic",
        states={"live": ["tests/presence/test_presence_role_conditions_246.py::test_privacy_settings_follow_manage_makerspace"], "closed_or_archived": ["tests/presence/test_presence_states_gmach3.py::test_now_config_put_and_privacy_patch_with_the_module_off_are_404_and_write_nothing"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-presence-privacy-PATCH]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("admin-presence-start", "POST"): E(
        "generic",
        states={"live": ["tests/groupings/test_scope_completeness_963.py::test_presence_check_in_refuses_an_out_of_scope_member_and_does_not_hide_the_in_scope_one", "tests/presence/test_presence_role_conditions_246.py::test_checking_in_twice_keeps_one_live_session_and_checking_out_twice_is_404"], "closed_or_archived": ["tests/presence/test_presence_states_gmach3.py::test_staff_check_in_after_a_check_out_opens_a_new_session_and_marks_the_old_one_staff_ended"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route[admin-presence-start-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_upkeep_gmach.py::test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route"],
    ),
    ("presence-end", "POST"): E(
        "generic",
        states={"live": ["tests/presence/test_cross_audit_presence_display_cx9_wp4.py::test_start_and_end_retries_keep_one_session_and_one_audit_across_dst", "tests/presence/test_http_flow_conditions_mod3.py::test_start_current_renew_end_each_audit_exactly_once_and_start_retry_is_idempotent"], "closed_or_archived": ["tests/presence/test_presence_states_gmach3.py::test_end_twice_is_an_idempotent_200_with_one_audit_and_the_ended_row_untouched", "tests/presence/test_presence_states_gmach3.py::test_end_closes_a_lapsed_session_that_was_never_ended_as_user_ended"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_is_denied_on_every_member_side_route[presence-end-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_member_gm2x.py::test_presence_routes_on_another_space_never_touch_another_members_rows"],
    ),
    ("presence-preferences", "PATCH"): E(
        "generic",
        states={"live": ["tests/presence/test_personal_routes_cx11b_g6.py::test_personal_presence_exact_owned_effect_and_nonmember_contract"], "closed_or_archived": ["tests/presence/test_presence_states_gmach3.py::test_preference_patch_with_only_an_ended_session_stores_the_preference_and_leaves_the_ended_row"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_is_denied_on_every_member_side_route[presence-preferences-PATCH]"],
        tenancy=["tests/flows/test_sweep_tenancy_member_gm2x.py::test_presence_routes_on_another_space_never_touch_another_members_rows"],
    ),
    ("presence-renew", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/p3_review7/test_presence_renewable.py::test_current_restores_expired_session_before_or_after_sweeper_and_renews"], "live": ["tests/p3_review7/test_presence_renewable.py::test_hint_does_not_authorize_a_later_renewal_after_staff_ends_it"]},
        roles=["tests/flows/test_sweep_roles_mach.py::test_anonymous_is_denied_on_every_member_side_route[presence-renew-POST]"],
        tenancy=["tests/flows/test_sweep_tenancy_member_gm2x.py::test_presence_routes_on_another_space_never_touch_another_members_rows"],
    ),
    ("presence-start", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_claim_acceptance_p7.py::test_claim_cannot_submit_machine_service_but_can_read_activity", "tests/accounts/test_claim_acceptance_p7.py::test_claim_completes_all_three_public_self_checkout_surfaces", "tests/accounts/test_claim_acceptance_p7.py::test_claim_creates_a_public_booking", "tests/presence/test_http_flow_conditions_mod3.py::test_start_current_renew_end_each_audit_exactly_once_and_start_retry_is_idempotent"], "closed_or_archived": ["tests/presence/test_presence_states_gmach3.py::test_start_after_the_session_was_ended_opens_a_new_one_and_keeps_the_ended_row", "tests/presence/test_presence_states_gmach3.py::test_start_after_the_session_expired_closes_it_as_expired_and_opens_a_new_one"]},
        roles=["tests/accounts/test_claim_acceptance_p7.py::test_claim_cannot_submit_machine_service_but_can_read_activity"],
        tenancy=["tests/flows/test_sweep_tenancy_member_gm2x.py::test_presence_routes_on_another_space_never_touch_another_members_rows"],
    ),
    ("space-display-register", "POST"): E(
        "generic",
        states={"live": ["tests/api_r2/test_person_credentials.py::test_app_cannot_ask_for_unregistered_scopes_and_switched_off_apps_stop", "tests/api_r2/test_person_credentials.py::test_app_registration_shows_secret_once_and_refuses_bad_input", "tests/api_r2/test_person_credentials.py::test_authorization_code_pkce_flow_consent_use_rotation_and_disconnect"], "closed_or_archived": ["tests/parity_0120/secfix_a/test_f4_display_security.py::test_revoked_screen_gets_the_same_404_on_the_header_route"]},
        na={"roles": "public by design: the caller proves itself with the token or code in the request body, so no role family applies"},
        roles=["tests/api_r2/test_person_credentials.py::test_app_cannot_ask_for_unregistered_scopes_and_switched_off_apps_stop", "tests/api_r2/test_person_credentials.py::test_denied_consent_returns_access_denied_to_the_app", "tests/parity_0120/secfix_a/test_f4_display_security.py::test_one_network_cannot_fill_the_registry"],
        tenancy=["tests/parity_0120/secfix_a/test_f4_display_security.py::test_revoked_screen_gets_the_same_404_on_the_header_route", "tests/parity_0120/space_display/test_pairing.py::test_switch_off_is_404_everywhere", "tests/parity_0120/space_display/test_pairing.py::test_token_is_scoped_to_its_space_and_unknown_token_is_404"],
    ),
}
