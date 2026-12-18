"""FLOW-MEMBER (decisions 1122/1123): membership plans and member tests (quizzes) edited in each state.

Only routes with a real state x edit test are registered; the remaining member, accounts, organizations,
groupings, forms, notifications, analytics and apiclients surfaces are still unregistered
(see FLOW-AUDIT-1.0.0-MEMBER.md).
"""
from __future__ import annotations

from .matrix_kit import E

_P = "tests/makerspaces/test_flow_member_plan_archive.py::"
_Q = "tests/forms_quiz/test_flow_member_quiz_edit_states.py::"
_QE = "tests/forms_quiz/test_quiz_endpoints.py::"
_MI = "tests/accounts/test_flow_member_merge_intent_states.py::"
_MF = "tests/accounts/test_flow_member_mfa_states.py::"
_ND = "tests/integrations/test_flow_member_destination_states.py::"
_DG = "tests/accounts/test_flow_member_device_grant_states.py::"
_IB = "tests/notifications/test_flow_member_inbox_states.py::"
_OL = "tests/organizations/test_flow_member_link_states.py::"
_PLAN_ST = "tests/admin_api/test_flow_staff_membership_1_0_0.py::test_plan_and_term_routes_by_state"  # FLOW-STAFF evidence (merged, decision 1138)
_PLAN_ST_R = "tests/admin_api/test_flow_staff_membership_1_0_0.py::test_plan_and_term_routes_role_families_and_tenancy"
_PLANS = "tests/makerspaces/test_membership_plans.py::test_staff_plan_and_term_api_is_scoped_and_module_gated"

EDIT_FLOW_MATRIX = {
    ("admin-membership-plan-detail", "PATCH"): E(
        "MembershipPlan",
        states={"active": [_P + "test_currency_edit_of_default_plan_refused_with_typed_400",
                           _P + "test_currency_edit_allowed_when_not_default_or_matching", _PLAN_ST],
                "inactive": [_P + "test_paid_renewal_opens_after_plan_deactivated",
                             _P + "test_deactivated_plan_raises_no_new_renewal_charge"],
                "archived": [_P + "test_paid_renewal_still_opens_after_plan_archived",
                             _P + "test_staff_cannot_open_a_new_term_on_an_archived_plan", _PLAN_ST]},
        roles=[_PLAN_ST_R], tenancy=[_PLANS, _PLAN_ST_R]),
    ("admin-quiz", "PATCH"): E(
        "Quiz",
        states={"live": [_QE + "test_edit_versions_diff_preview_and_archive"],
                "has_attempts": [_Q + "test_pending_attempt_is_graded_against_its_own_revision_after_an_edit",
                                 _Q + "test_lowering_max_attempts_below_used_closes_the_test"],
                "archived": [_Q + "test_editing_an_archived_quiz_bumps_the_revision_without_reopening_it"]},
        tenancy=[_QE + "test_staff_refusals_and_switches"],
        roles=[_QE + "test_staff_refusals_and_switches"]),
    ("member-quiz-attempts", "POST"): E(
        "Quiz",
        states={"live": [_Q + "test_submit_against_a_stale_revision_is_refused_and_uses_no_attempt"],
                "has_attempts": [_Q + "test_lowering_max_attempts_below_used_closes_the_test"],
                "archived": [_Q + "test_archived_quiz_refuses_new_attempts_but_keeps_history"]},
        tenancy=[_QE + "test_outsiders_and_staff_without_membership_cannot_take_tests"],
        roles=[_QE + "test_outsiders_and_staff_without_membership_cannot_take_tests"]),

    # Account merge: one entry per step, the intent state decides what is allowed (decision 1133).
    ("auth-account-merge-prove", "POST"): E(
        "MergeIntent",
        states={"started": [_MI + "test_foreign_account_gets_404_and_anonymous_gets_401", "tests/accounts/test_merge_proofs.py::test_email_codes_need_both_codes"],
                "proved": [_MI + "test_foreign_account_gets_404_and_anonymous_gets_401", "tests/accounts/test_merge_proofs.py::test_email_codes_need_both_codes"],
                "consumed": [_MI + "test_terminal_intent_answers_410_proof_expired_and_moves_nothing"],
                "cancelled": [_MI + "test_terminal_intent_answers_410_proof_expired_and_moves_nothing"],
                "expired": [_MI + "test_terminal_intent_answers_410_proof_expired_and_moves_nothing"]},
        roles=[_MI + "test_foreign_account_gets_404_and_anonymous_gets_401"],
        tenancy=[_MI + "test_foreign_account_gets_404_and_anonymous_gets_401"]),
    ("auth-account-merge-resend", "POST"): E(
        "MergeIntent",
        states={"started": [_MI + "test_foreign_account_gets_404_and_anonymous_gets_401", "tests/accounts/test_merge_proofs.py::test_resend_replaces_codes_and_cancel_ends_the_intent"],
                "proved": [_MI + "test_proved_intent_contract", _MI + "test_foreign_account_gets_404_and_anonymous_gets_401", "tests/accounts/test_merge_proofs.py::test_resend_replaces_codes_and_cancel_ends_the_intent"],
                "consumed": [_MI + "test_terminal_intent_answers_410_proof_expired_and_moves_nothing"],
                "cancelled": [_MI + "test_terminal_intent_answers_410_proof_expired_and_moves_nothing"],
                "expired": [_MI + "test_terminal_intent_answers_410_proof_expired_and_moves_nothing"]},
        roles=[_MI + "test_foreign_account_gets_404_and_anonymous_gets_401"],
        tenancy=[_MI + "test_foreign_account_gets_404_and_anonymous_gets_401"]),
    ("auth-account-merge-cancel", "POST"): E(
        "MergeIntent",
        states={"started": [_MI + "test_foreign_account_gets_404_and_anonymous_gets_401", "tests/accounts/test_merge_proofs.py::test_resend_replaces_codes_and_cancel_ends_the_intent"],
                "proved": [_MI + "test_proved_intent_contract", _MI + "test_foreign_account_gets_404_and_anonymous_gets_401", "tests/accounts/test_merge_proofs.py::test_resend_replaces_codes_and_cancel_ends_the_intent"],
                "consumed": [_MI + "test_cancel_of_a_terminal_intent_is_idempotent"],
                "cancelled": [_MI + "test_cancel_of_a_terminal_intent_is_idempotent"],
                "expired": [_MI + "test_cancel_of_a_terminal_intent_is_idempotent"]},
        roles=[_MI + "test_foreign_account_gets_404_and_anonymous_gets_401"],
        tenancy=[_MI + "test_foreign_account_gets_404_and_anonymous_gets_401"]),
    ("auth-account-merge-confirm", "POST"): E(
        "MergeIntent",
        states={"started": [_MI + "test_foreign_account_gets_404_and_anonymous_gets_401", _MI + "test_started_intent_cannot_be_confirmed_but_can_resend_and_cancel", "tests/accounts/test_merge_engine.py::test_a_completed_merge_is_never_repeated"],
                "proved": [_MI + "test_proved_intent_contract", _MI + "test_foreign_account_gets_404_and_anonymous_gets_401", "tests/accounts/test_merge_engine.py::test_a_completed_merge_is_never_repeated"],
                "consumed": [_MI + "test_terminal_intent_answers_410_proof_expired_and_moves_nothing"],
                "cancelled": [_MI + "test_terminal_intent_answers_410_proof_expired_and_moves_nothing"],
                "expired": [_MI + "test_terminal_intent_answers_410_proof_expired_and_moves_nothing"]},
        roles=[_MI + "test_foreign_account_gets_404_and_anonymous_gets_401"],
        tenancy=[_MI + "test_foreign_account_gets_404_and_anonymous_gets_401"]),
    ("auth-mfa-disable", "POST"): E(
        "MfaState",
        states={"not_enrolled": [_MF + "test_not_enrolled_person_is_refused_403_never_500"],
                "enrolled": [_MF + "test_wrong_password_is_401_and_changes_nothing_when_enrolled",
                             _MF + "test_enrolled_member_can_regenerate_then_disable"],
                "staff_required": [_MF + "test_staff_cannot_remove_their_last_factor"]},
        roles=[_MF + "test_anonymous_is_401"],
        na={"tenancy": "Acts only on the caller's own account; there is no foreign id in the path."}),
    ("auth-mfa-recovery", "POST"): E(
        "MfaState",
        states={"not_enrolled": [_MF + "test_not_enrolled_person_is_refused_403_never_500"],
                "enrolled": [_MF + "test_wrong_password_is_401_and_changes_nothing_when_enrolled",
                             _MF + "test_enrolled_member_can_regenerate_then_disable"],
                "staff_required": [_MF + "test_enrolled_staff_may_regenerate_recovery_codes"]},
        roles=[_MF + "test_anonymous_is_401"],
        na={"tenancy": "Acts only on the caller's own account; there is no foreign id in the path."}),
    ("admin-notification-destination-detail", "PUT"): E(
        "NotificationDestination",
        states={"active": [_ND + "test_put_in_each_state_keeps_the_stored_credential_and_is_audited"], "inactive": [_ND + "test_put_in_each_state_keeps_the_stored_credential_and_is_audited"]},
        roles=[_ND + "test_roles_and_tenancy_for_destination_edits"],
        tenancy=[_ND + "test_roles_and_tenancy_for_destination_edits"]),
    ("admin-notification-destination-detail", "DELETE"): E(
        "NotificationDestination",
        states={"active": [_ND + "test_delete_in_each_state_keeps_delivery_history_and_audits"], "inactive": [_ND + "test_delete_in_each_state_keeps_delivery_history_and_audits"]},
        roles=[_ND + "test_roles_and_tenancy_for_destination_edits"],
        tenancy=[_ND + "test_roles_and_tenancy_for_destination_edits"]),
    ("auth-passkey-detail", "PATCH"): E(
        "Passkey",
        states={"registered": ['tests/accounts/test_flow_member_passkey_phone_cells.py::test_rename_own_passkey_is_audited_and_trimmed', 'tests/accounts/test_flow_member_passkey_phone_cells.py::test_rename_and_remove_need_recent_reauthentication'], "last_factor": ['tests/accounts/test_flow_member_passkey_phone_cells.py::test_rename_own_passkey_is_audited_and_trimmed'], "switched_off": ['tests/accounts/test_passkey_rp_id.py::test_passkeys_switched_off_by_the_platform']},
        roles=["tests/accounts/test_flow_member_passkey_phone_cells.py::test_anonymous_cannot_rename_or_remove_a_passkey"],
        tenancy=["tests/accounts/test_flow_member_passkey_phone_cells.py::test_a_foreign_passkey_id_is_404_for_rename_and_remove_and_changes_nothing"],
        ),
    ("auth-passkey-detail", "DELETE"): E(
        "Passkey",
        states={"registered": ['tests/accounts/test_passkey_rp_id.py::test_staff_cannot_remove_their_last_factor_but_members_can', 'tests/accounts/test_flow_member_passkey_phone_cells.py::test_rename_and_remove_need_recent_reauthentication'], "last_factor": ['tests/accounts/test_passkey_rp_id.py::test_staff_cannot_remove_their_last_factor_but_members_can'], "switched_off": ['tests/accounts/test_passkey_rp_id.py::test_passkeys_switched_off_by_the_platform']},
        roles=["tests/accounts/test_flow_member_passkey_phone_cells.py::test_anonymous_cannot_rename_or_remove_a_passkey"],
        tenancy=["tests/accounts/test_flow_member_passkey_phone_cells.py::test_a_foreign_passkey_id_is_404_for_rename_and_remove_and_changes_nothing"],
        ),
    ("auth-passkeys-register-options", "POST"): E(
        "Passkey",
        states={"registered": ['tests/accounts/test_passkey_rp_id.py::test_register_then_sign_in_is_verified_with_the_passkey_method', 'tests/accounts/test_passkey_rp_id.py::test_registration_needs_recent_reauthentication'], "last_factor": ['tests/accounts/test_passkey_rp_id.py::test_staff_passkey_satisfies_staff_routes'], "switched_off": ['tests/accounts/test_passkey_rp_id.py::test_passkeys_switched_off_by_the_platform']},
        roles=["tests/accounts/test_passkey_rp_id.py::test_registration_needs_recent_reauthentication"],
        
        na={'tenancy': "Acts only on the caller's own credentials; there is no foreign id in the path."},),
    ("auth-passkeys-register-verify", "POST"): E(
        "Passkey",
        states={"registered": ['tests/accounts/test_passkey_rp_id.py::test_register_then_sign_in_is_verified_with_the_passkey_method', 'tests/accounts/test_passkey_rp_id.py::test_registration_needs_recent_reauthentication'], "last_factor": ['tests/accounts/test_passkey_rp_id.py::test_staff_passkey_satisfies_staff_routes'], "switched_off": ['tests/accounts/test_passkey_rp_id.py::test_passkeys_switched_off_by_the_platform']},
        roles=["tests/accounts/test_passkey_rp_id.py::test_registration_needs_recent_reauthentication"],
        
        na={'tenancy': "Acts only on the caller's own credentials; there is no foreign id in the path."},),
    ("auth-passkeys-authenticate-options", "POST"): E(
        "Passkey",
        states={"registered": ['tests/accounts/test_passkey_rp_id.py::test_register_then_sign_in_is_verified_with_the_passkey_method', 'tests/accounts/test_passkey_rp_id.py::test_sign_count_regression_and_replay_are_refused'], "last_factor": ['tests/accounts/test_passkey_rp_id.py::test_staff_passkey_satisfies_staff_routes'], "switched_off": ['tests/accounts/test_passkey_rp_id.py::test_passkeys_switched_off_by_the_platform']},
        
        
        na={'roles': 'Public sign-in route: the signed assertion is the credential, no role gate.', 'tenancy': 'Public sign-in route with no tenant id in the path.'},),
    ("auth-passkeys-authenticate-verify", "POST"): E(
        "Passkey",
        states={"registered": ['tests/accounts/test_passkey_rp_id.py::test_register_then_sign_in_is_verified_with_the_passkey_method', 'tests/accounts/test_passkey_rp_id.py::test_sign_count_regression_and_replay_are_refused'], "last_factor": ['tests/accounts/test_passkey_rp_id.py::test_staff_passkey_satisfies_staff_routes'], "switched_off": ['tests/accounts/test_passkey_rp_id.py::test_passkeys_switched_off_by_the_platform']},
        
        
        na={'roles': 'Public sign-in route: the signed assertion is the credential, no role gate.', 'tenancy': 'Public sign-in route with no tenant id in the path.'},),
    ("auth-phone-login-start", "POST"): E(
        "PhoneNumber",
        states={"unlinked": ['tests/accounts/test_phone_auth_p8.py::test_login_start_response_is_identical_for_known_and_unknown_numbers'], "unverified": ['tests/accounts/test_phone_auth_p8.py::test_an_unverified_number_cannot_be_used_to_sign_in'], "verified": ['tests/accounts/test_phone_auth_p8.py::test_verified_number_signs_the_member_in_with_a_member_surface_token'], "switched_off": ['tests/accounts/test_phone_auth_p8.py::test_login_start_404s_when_sms_is_unconfigured']},
        
        
        na={'roles': 'Public sign-in route: the code is the credential, no role gate.', 'tenancy': 'Public sign-in route with no tenant id in the path.', 'owned_by_other': 'A number is verified on one account only (test_two_accounts_cannot_hold_the_same_verified_number).'},),
    ("auth-phone-login-confirm", "POST"): E(
        "PhoneNumber",
        states={"unlinked": ['tests/accounts/test_phone_auth_p8.py::test_a_code_issued_for_one_number_does_not_validate_against_another'], "unverified": ['tests/accounts/test_phone_auth_p8.py::test_an_unverified_number_cannot_be_used_to_sign_in'], "verified": ['tests/accounts/test_phone_auth_p8.py::test_a_code_is_single_use'], "switched_off": ['tests/accounts/test_phone_auth_p8.py::test_disabling_the_master_switch_hides_the_feature_without_losing_credentials']},
        
        
        na={'roles': 'Public sign-in route: the code is the credential, no role gate.', 'tenancy': 'Public sign-in route with no tenant id in the path.', 'owned_by_other': 'A number is verified on one account only (test_two_accounts_cannot_hold_the_same_verified_number).'},),
    ("auth-phone-link-start", "POST"): E(
        "PhoneNumber",
        states={"unlinked": ['tests/accounts/test_phone_auth_p8.py::test_linking_verifies_the_number_and_makes_login_possible'], "unverified": ['tests/accounts/test_phone_auth_p8.py::test_editing_the_number_clears_its_verified_stamp'], "verified": ['tests/accounts/test_phone_auth_p8.py::test_linking_does_not_overwrite_an_existing_contact_number'], "owned_by_other": ['tests/accounts/test_phone_auth_p8.py::test_linking_a_number_owned_by_someone_else_reveals_nothing_at_start'], "switched_off": ['tests/accounts/test_phone_auth_p8.py::test_disabling_the_master_switch_hides_the_feature_without_losing_credentials']},
        roles=["tests/accounts/test_reauthentication_api_links.py::test_link_api_writes_require_recent_session_proof"],
        
        na={'tenancy': "Acts only on the caller's own credentials; there is no foreign id in the path."},),
    ("auth-phone-link-confirm", "POST"): E(
        "PhoneNumber",
        states={"unlinked": ['tests/accounts/test_phone_auth_p8.py::test_linking_verifies_the_number_and_makes_login_possible'], "unverified": ['tests/accounts/test_phone_auth_p8.py::test_editing_the_number_clears_its_verified_stamp'], "verified": ['tests/accounts/test_phone_auth_p8.py::test_linking_does_not_overwrite_an_existing_contact_number'], "owned_by_other": ['tests/accounts/test_phone_auth_p8.py::test_confirming_a_number_owned_by_someone_else_is_refused'], "switched_off": ['tests/accounts/test_phone_auth_p8.py::test_disabling_the_master_switch_hides_the_feature_without_losing_credentials']},
        roles=["tests/accounts/test_reauthentication_api_links.py::test_link_api_writes_require_recent_session_proof"],
        
        na={'tenancy': "Acts only on the caller's own credentials; there is no foreign id in the path."},),
    ("auth-phone-unlink", "DELETE"): E(
        "PhoneNumber",
        states={"unlinked": ['tests/accounts/test_flow_member_passkey_phone_cells.py::test_unlinking_a_number_that_was_never_linked_is_idempotent'], "verified": ['tests/accounts/test_phone_auth_p8.py::test_unlinking_clears_the_identity'], "unverified": ['tests/accounts/test_phone_auth_p8.py::test_unlinking_clears_the_identity'], "switched_off": ['tests/accounts/test_phone_auth_p8.py::test_disabling_the_master_switch_hides_the_feature_without_losing_credentials']},
        roles=["tests/accounts/test_flow_member_passkey_phone_cells.py::test_phone_unlink_is_401_for_anonymous"],
        
        na={'tenancy': "Acts only on the caller's own credentials; there is no foreign id in the path.", 'owned_by_other': "Unlink acts on the caller's own number; another account's number is never addressed."},),
    ("admin-smart-group-archive", "POST"): E(
        "SmartGroup",
        states={"live": ["tests/groupings/test_flow_member_groupings_states.py::test_archive_is_allowed_once_no_live_plan_uses_the_group"], "archived": ["tests/groupings/test_flow_member_groupings_states.py::test_archive_is_allowed_once_no_live_plan_uses_the_group"], "used_by_plan": ["tests/groupings/test_flow_member_groupings_states.py::test_archiving_a_group_a_live_plan_renews_by_is_refused_naming_the_plan"]},
        roles=["tests/groupings/test_flow_member_groupings_states.py::test_group_routes_by_state_roles_and_tenancy"], tenancy=["tests/groupings/test_flow_member_groupings_states.py::test_group_routes_by_state_roles_and_tenancy"]),
    ("admin-smart-group-restore", "POST"): E(
        "SmartGroup",
        states={"live": ["tests/groupings/test_flow_member_groupings_states.py::test_archive_is_allowed_once_no_live_plan_uses_the_group"], "archived": ["tests/groupings/test_flow_member_groupings_states.py::test_archive_is_allowed_once_no_live_plan_uses_the_group"], "used_by_plan": ["tests/groupings/test_flow_member_groupings_states.py::test_archive_is_allowed_once_no_live_plan_uses_the_group"]},
        roles=["tests/groupings/test_flow_member_groupings_states.py::test_group_routes_by_state_roles_and_tenancy"], tenancy=["tests/groupings/test_flow_member_groupings_states.py::test_group_routes_by_state_roles_and_tenancy"]),
    ("admin-smart-group", "PATCH"): E(
        "SmartGroup",
        states={"live": ["tests/groupings/test_flow_member_groupings_states.py::test_group_routes_by_state_roles_and_tenancy"], "archived": ["tests/groupings/test_flow_member_groupings_states.py::test_group_routes_by_state_roles_and_tenancy"], "used_by_plan": ["tests/groupings/test_flow_member_groupings_states.py::test_group_routes_by_state_roles_and_tenancy"]},
        roles=["tests/groupings/test_flow_member_groupings_states.py::test_group_routes_by_state_roles_and_tenancy"], tenancy=["tests/groupings/test_flow_member_groupings_states.py::test_group_routes_by_state_roles_and_tenancy"]),
    ("admin-grouping-dimension-archive", "POST"): E(
        "GroupingDimension",
        states={"live": ["tests/groupings/test_flow_member_groupings_states.py::test_dimension_and_value_archive_restore_in_each_state"], "archived": ["tests/groupings/test_flow_member_groupings_states.py::test_dimension_and_value_archive_restore_in_each_state"]},
        roles=["tests/groupings/test_groupings_api.py::test_switch_off_is_404_and_no_action_is_403"], tenancy=["tests/groupings/test_groupings_api.py::test_other_tenants_staff_get_404"]),
    ("admin-grouping-dimension-restore", "POST"): E(
        "GroupingDimension",
        states={"live": ["tests/groupings/test_flow_member_groupings_states.py::test_dimension_and_value_archive_restore_in_each_state"], "archived": ["tests/groupings/test_flow_member_groupings_states.py::test_dimension_and_value_archive_restore_in_each_state"]},
        roles=["tests/groupings/test_groupings_api.py::test_switch_off_is_404_and_no_action_is_403"], tenancy=["tests/groupings/test_groupings_api.py::test_other_tenants_staff_get_404"]),
    ("admin-grouping-value-archive", "POST"): E(
        "GroupingValue",
        states={"live": ["tests/groupings/test_flow_member_groupings_states.py::test_dimension_and_value_archive_restore_in_each_state"], "archived": ["tests/groupings/test_flow_member_groupings_states.py::test_dimension_and_value_archive_restore_in_each_state"], "has_children": ["tests/groupings/test_flow_member_groupings_states.py::test_dimension_and_value_archive_restore_in_each_state"]},
        roles=["tests/groupings/test_groupings_api.py::test_switch_off_is_404_and_no_action_is_403"], tenancy=["tests/groupings/test_groupings_api.py::test_other_tenants_staff_get_404"]),
    ("admin-grouping-value-restore", "POST"): E(
        "GroupingValue",
        states={"live": ["tests/groupings/test_flow_member_groupings_states.py::test_dimension_and_value_archive_restore_in_each_state"], "archived": ["tests/groupings/test_flow_member_groupings_states.py::test_dimension_and_value_archive_restore_in_each_state"], "has_children": ["tests/groupings/test_flow_member_groupings_states.py::test_dimension_and_value_archive_restore_in_each_state"]},
        roles=["tests/groupings/test_groupings_api.py::test_switch_off_is_404_and_no_action_is_403"], tenancy=["tests/groupings/test_groupings_api.py::test_other_tenants_staff_get_404"]),
    ("admin-grouping-value-create", "POST"): E(
        "GroupingDimension",
        states={"live": ["tests/groupings/test_groupings_api.py::test_dimension_value_lifecycle_is_audited"], "archived": ["tests/groupings/test_flow_member_groupings_states.py::test_dimension_and_value_archive_restore_in_each_state"]},
        roles=["tests/groupings/test_groupings_api.py::test_switch_off_is_404_and_no_action_is_403"], tenancy=["tests/groupings/test_groupings_api.py::test_other_tenants_staff_get_404"]),
    ("member-details", "PUT"): E(
        "MemberDetails",
        states={"active_member": ["tests/member_answers/test_flow_member_details_put_states.py::test_form_changed_after_answers_keeps_history_and_validates_against_the_current_form", "tests/member_answers/test_member_details_api.py::test_put_stores_the_answers_and_the_audit_row_holds_keys_never_values", "tests/member_answers/test_member_details_api.py::test_put_runs_the_join_forms_own_validation"],
                "no_form": ["tests/member_answers/test_member_details_api.py::test_a_space_with_no_form_has_nothing_to_complete"],
                "suspended_or_revoked": ["tests/member_answers/test_flow_member_details_put_states.py::test_suspended_member_is_403_and_nothing_is_stored", "tests/member_answers/test_flow_member_details_put_states.py::test_revoked_membership_is_404_and_nothing_is_stored"],
                "switched_off": ["tests/member_answers/test_member_details_api.py::test_switch_off_is_404_for_read_and_write"]},
        roles=["tests/member_answers/test_flow_member_details_put_states.py::test_staff_without_a_member_row_and_anonymous_are_refused"],
        tenancy=["tests/member_answers/test_flow_member_details_put_states.py::test_another_spaces_member_gets_404_and_cannot_write_here"]),

    # Device grants and the event-role step-up (decision 1139).
    ("device-grant-detail", "DELETE"): E(
        "DeviceGrant",
        states={"active": [_DG + "test_revoking_an_active_device_is_audited_and_ends_only_that_session",
                           "tests/api_r2/test_native_auth_0120.py::test_revoking_one_device_ends_only_that_device"],
                "revoked": [_DG + "test_revoking_an_already_revoked_device_is_204_and_keeps_the_first_revocation_stamp"]},
        roles=[_DG + "test_a_foreign_grant_id_is_404_and_changes_nothing_and_anonymous_is_401"],
        tenancy=[_DG + "test_a_foreign_grant_id_is_404_and_changes_nothing_and_anonymous_is_401"]),
    ("device-event-grant", "POST"): E(
        "EventRole",
        states={"none": [_DG + "test_lost_event_role_and_unknown_event_get_the_same_403_and_issue_nothing"],
                "active": [_DG + "test_active_event_role_steps_up_to_an_event_grant_limited_to_that_event"],
                "lost": [_DG + "test_lost_event_role_and_unknown_event_get_the_same_403_and_issue_nothing"]},
        roles=[_DG + "test_event_grant_is_401_for_anonymous"],
        na={"tenancy": "The event id is a body field; an unknown or foreign event answers the same 403 as a lost role (covered under states)."}),
    ("inbox-read", "POST"): E(
        "InboxRow",
        states={st: [_IB + "test_every_row_action_from_every_row_state_lands_in_the_decided_state"] for st in ("visible", "snoozed", "archived")},
        roles=[_IB + "test_foreign_row_foreign_space_and_anonymous_are_refused_and_change_nothing"],
        tenancy=[_IB + "test_foreign_row_foreign_space_and_anonymous_are_refused_and_change_nothing"]),
    ("inbox-snooze", "POST"): E(
        "InboxRow",
        states={st: [_IB + "test_every_row_action_from_every_row_state_lands_in_the_decided_state"] for st in ("visible", "snoozed", "archived")},
        roles=[_IB + "test_foreign_row_foreign_space_and_anonymous_are_refused_and_change_nothing"],
        tenancy=[_IB + "test_foreign_row_foreign_space_and_anonymous_are_refused_and_change_nothing"]),
    ("inbox-archive", "POST"): E(
        "InboxRow",
        states={st: [_IB + "test_every_row_action_from_every_row_state_lands_in_the_decided_state"] for st in ("visible", "snoozed", "archived")},
        roles=[_IB + "test_foreign_row_foreign_space_and_anonymous_are_refused_and_change_nothing"],
        tenancy=[_IB + "test_foreign_row_foreign_space_and_anonymous_are_refused_and_change_nothing"]),
    ("inbox-restore", "POST"): E(
        "InboxRow",
        states={st: [_IB + "test_every_row_action_from_every_row_state_lands_in_the_decided_state"] for st in ("visible", "snoozed", "archived")},
        roles=[_IB + "test_foreign_row_foreign_space_and_anonymous_are_refused_and_change_nothing"],
        tenancy=[_IB + "test_foreign_row_foreign_space_and_anonymous_are_refused_and_change_nothing"]),
    ("admin-organization-link-delete", "DELETE"): E(
        "OrgAuthority",
        states={"linked": [_OL + "test_deleting_the_link_ends_org_authority_at_once_and_keeps_membership_and_audit"],
                "unlinked": [_OL + "test_a_link_that_does_not_exist_for_this_pair_is_404_and_leaves_the_real_link_alone"]},
        roles=[_OL + "test_delete_needs_recent_reauthentication_and_a_superadmin_and_changes_nothing_otherwise"],
        tenancy=[_OL + "test_a_link_that_does_not_exist_for_this_pair_is_404_and_leaves_the_real_link_alone"]),
}
