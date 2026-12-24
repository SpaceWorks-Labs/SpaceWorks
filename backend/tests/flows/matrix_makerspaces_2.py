"""Edit-flow registry for the `makerspaces` module (part 2/3) (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

_NOT_ME = "tests/makerspaces/test_guardian_link_http_screens07.py::test_the_connected_account_can_say_it_is_not_the_guardian"

EDIT_FLOW_MATRIX = {
    ("member-admission-file", "DELETE"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_application_files_989.py::test_presign_complete_and_discard_routes"]},
    ),
    ("member-admission-file-complete", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_application_files_989.py::test_presign_complete_and_discard_routes"]},
    ),
    ("member-admission-file-presign", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_application_files_989.py::test_presign_complete_and_discard_routes", "tests/makerspaces/test_application_files_989.py::test_presign_for_a_request_waits_for_an_editable_state_and_is_the_owners"]},
    ),
    ("member-admission-form", "PUT"): E(
        "generic",
    ),
    ("member-admission-photo", "POST"): E(
        "generic",
    ),
    ("member-admission-vouch", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_membership_admission_api.py::test_voucher_response_never_contains_private_answers_or_payment"], "closed_or_archived": ["tests/makerspaces/test_membership_admission_review.py::test_vouch_http_scopes_local_member_and_refuses_foreign_or_revoked_member"]},
        tenancy=["tests/makerspaces/test_membership_admission_review.py::test_vouch_http_scopes_local_member_and_refuses_foreign_or_revoked_member"],
    ),
    ("member-card", "PATCH"): E(
        "generic",
        states={"closed_or_archived": ["tests/makerspaces/test_member_card_remaining.py::test_card_issue_refuses_revoked_members_and_name_and_reissue_are_audited"], "live": ["tests/test_member_cards.py::test_member_reads_own_card_and_preview_but_not_someone_elses"]},
    ),
    ("member-card-photo", "DELETE"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_join_d_card_photo.py::test_a_pending_photo_does_not_clear_reprint_and_removal_after_a_print_flags_it", "tests/makerspaces/test_member_card_photo_lifecycle.py::test_finalize_requires_consent_promotes_once_and_delete_releases_quota"]},
    ),
    ("member-card-photo", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_member_card_photo_lifecycle.py::test_presign_binds_mime_and_only_allows_the_staging_key"]},
    ),
    ("member-card-photo", "PUT"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_join_d_card_photo.py::test_a_pending_photo_does_not_clear_reprint_and_removal_after_a_print_flags_it", "tests/makerspaces/test_join_d_card_photo.py::test_a_photo_change_after_a_print_flags_reprint_and_a_print_clears_it_without_rotating_the_qr", "tests/makerspaces/test_join_d_card_photo.py::test_hub_lists_pending_card_photos_only_when_on_and_only_in_scope"]},
        tenancy=["tests/makerspaces/test_join_d_card_photo.py::test_review_refuses_other_spaces_missing_action_and_out_of_unit_managers"],
    ),
    ("member-card-photo-from-profile", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_role_census_cx9_wp4r3a.py::test_every_legal_role_union_and_revocation_has_exact_actions_without_writes", "tests/backup/test_import_backup_script_host.py::test_failing_preflight_precedes_environment_and_service_mutation", "tests/billing_docs/test_r1_bills.py::test_bill_is_append_only_and_one_per_payment_even_when_bypassing_model_save"], "closed_or_archived": ["tests/backup/test_archive_security.py::test_content_ledger_rejects_duplicate_paths"]},
        roles=["tests/accounts/test_role_census_cx9_wp4r3a.py::test_every_legal_role_union_and_revocation_has_exact_actions_without_writes", "tests/census/test_roles_census_D07.py::test_every_role_is_refused_by_staff_permission_when_restricted", "tests/makerspaces/test_capability_eligibility_cx6.py::test_each_live_capability_switch_and_each_declared_dependency"],
        tenancy=["tests/config/test_transaction_connection_hygiene.py::test_guard_terminates_a_deliberately_leaked_idle_transaction", "tests/tenant_migration/test_source_gate_locks.py::test_app_connection_reopen_cannot_release_or_strand_boundary_lock", "tests/tenant_migration/test_source_gate_locks.py::test_live_request_uses_no_session_lock_across_app_transaction_boundary"],
    ),
    ("member-day-pass-purchase", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_guest_pass_api.py::test_day_pass_purchase_needs_the_switch_and_issues_a_free_pass"]},
    ),
    ("member-erasure-request-withdraw", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_membership_erasure.py::test_reject_needs_a_note_and_member_can_withdraw", "tests/makerspaces/test_notice_proofs_d15_erasure.py::test_erasure_rejected_tells_only_the_requesting_member_once_and_a_refused_or_withdrawn_request_adds_none"]},
    ),
    ("member-erasure-requests", "POST"): E(
        "generic",
        states={"live": ["tests/maintenance/test_incident_assignees_0120.py::test_machine_incident_offers_space_manager_and_machine_manager_not_inventory_manager", "tests/maintenance/test_incident_assignees_0120.py::test_other_area_incident_offers_only_space_managers", "tests/makerspaces/test_membership_erasure.py::test_member_asks_staff_approve_record_is_blanked_money_and_audit_kept"]},
        tenancy=["tests/maintenance/test_incident_assignees_0120.py::test_machine_incident_offers_space_manager_and_machine_manager_not_inventory_manager", "tests/maintenance/test_incident_assignees_0120.py::test_other_area_incident_offers_only_space_managers", "tests/makerspaces/test_membership_erasure.py::test_off_switch_is_a_404_and_keeps_requests"],
    ),
    ("member-global-profile", "PATCH"): E(
        "generic",
    ),
    ("member-global-profile", "PUT"): E(
        "generic",
        states={"live": ["tests/parity_0120/profile_2/test_defaults_and_access.py::test_status_note_cap_and_preset", "tests/parity_0120/profile_2/test_real_results.py::test_import_copies_only_the_callers_own_real_submission_once", "tests/parity_0120/profile_2/test_username_required.py::test_a_non_bearer_principal_can_write_without_a_handle"]},
    ),
    ("member-global-profile-achievement-detail", "DELETE"): E(
        "generic",
    ),
    ("member-global-profile-achievement-detail", "PATCH"): E(
        "generic",
    ),
    ("member-global-profile-achievements", "POST"): E(
        "generic",
        states={"live": ["tests/parity_0120/profile_2/test_self_reported_and_import.py::test_crud_is_owner_scoped_and_audited_without_content", "tests/parity_0120/profile_2/test_self_reported_and_import.py::test_validation_https_future_date_and_cap"]},
    ),
    ("member-global-profile-handle", "DELETE"): E(
        "generic",
    ),
    ("member-global-profile-handle", "POST"): E(
        "generic",
        states={"live": ["tests/api_r2/test_prod_delta_charge_admission.py::test_handleless_charge_checkout_keeps_the_narrow_restricted_exception", "tests/parity_0120/profile_2/test_username_required.py::test_allow_list_sign_out_choose_handle_and_availability"]},
    ),
    ("member-global-profile-image", "DELETE"): E(
        "generic",
    ),
    ("member-global-profile-image", "POST"): E(
        "generic",
    ),
    ("member-global-profile-image", "PUT"): E(
        "generic",
    ),
    ("member-global-profile-project-import", "POST"): E(
        "generic",
        states={"live": ["tests/parity_0120/profile_2/test_real_results.py::test_a_submission_that_is_not_submitted_cannot_be_imported", "tests/parity_0120/profile_2/test_real_results.py::test_import_copies_only_the_callers_own_real_submission_once"]},
        roles=["tests/parity_0120/profile_2/test_real_results.py::test_a_submission_that_is_not_submitted_cannot_be_imported"],
    ),
    ("member-global-profile-timeline", "POST"): E(
        "generic",
    ),
    ("member-global-profile-timeline-detail", "DELETE"): E(
        "generic",
    ),
    ("member-global-profile-timeline-detail", "PATCH"): E(
        "generic",
    ),
    ("member-guardian-consent-revoke", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_minors_consent.py::test_staff_and_guardian_routes_round_trip"]},
    ),
    ("member-guardian-consent-sign", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_minors_consent.py::test_staff_and_guardian_routes_round_trip"]},
    ),
    ("member-guardian-leave", "POST"): E(
        "generic",
        states={"live": [_NOT_ME], "closed_or_archived": [_NOT_ME]},
        roles=[_NOT_ME], tenancy=[_NOT_ME],
    ),
    ("member-guest-pass-waiver", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_guest_pass_api.py::test_holder_sees_only_their_own_passes_and_must_accept_the_waiver_explicitly"]},
    ),
    ("member-lost-found-claim", "POST"): E(
        "generic",
        states={"live": ["tests/review_984/test_fixes_ops_review984.py::test_staff_can_decline_a_claim_request_and_the_next_member_may_ask"]},
    ),
    ("member-membership-consents", "DELETE"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_membership_consent.py::test_give_withdraw_and_give_again_keeps_every_period"]},
    ),
    ("member-membership-consents", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_membership_consent.py::test_give_withdraw_and_give_again_keeps_every_period", "tests/makerspaces/test_membership_consent.py::test_off_switch_hides_the_ledger_and_keeps_the_rows", "tests/makerspaces/test_membership_consent.py::test_unknown_purpose_is_refused_and_other_members_cannot_write"]},
        roles=["tests/makerspaces/test_membership_consent.py::test_unknown_purpose_is_refused_and_other_members_cannot_write"],
    ),
    ("member-membership-pause", "DELETE"): E(
        "MemberPause",
        states={"none": ["tests/comp4/test_flow_member_pause_states.py::test_member_end_with_no_active_pause_is_404_and_changes_nothing"],
                "member_pause": ["tests/comp4/test_membership_freeze.py::test_member_self_service_needs_its_own_switch"],
                "staff_pause": ["tests/review_984/test_pause_review984.py::test_a_member_cannot_end_a_pause_that_staff_imposed"]},
        roles=["tests/comp4/test_flow_member_pause_states.py::test_anonymous_is_401_on_the_member_pause_route"],
        tenancy=["tests/comp4/test_membership_freeze.py::test_a_member_cannot_pause_someone_else_or_read_another_space"]),
    ("member-membership-pause", "POST"): E(
        "MemberPause",
        states={"none": ["tests/comp4/test_membership_freeze.py::test_member_self_service_needs_its_own_switch"],
                "member_pause": ["tests/comp4/test_flow_member_pause_states.py::test_member_start_when_a_pause_is_already_active_is_400_and_adds_no_second_row"],
                "staff_pause": ["tests/comp4/test_flow_member_pause_states.py::test_member_start_while_staff_imposed_pause_is_active_is_400"]},
        roles=["tests/comp4/test_flow_member_pause_states.py::test_anonymous_is_401_on_the_member_pause_route", "tests/comp4/test_membership_freeze.py::test_member_self_service_needs_its_own_switch"],
        tenancy=["tests/comp4/test_membership_freeze.py::test_a_member_cannot_pause_someone_else_or_read_another_space"]),
    ("member-profile", "PATCH"): E(
        "generic",
        states={"live": ["tests/p3_wire/test_profiles.py::test_profile_preview_verification_comes_from_selected_membership", "tests/profiles_contract/test_self_service.py::test_profile_patch_handle_and_timeline_crud"]},
    ),
    ("member-profile", "PUT"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_cross_audit_people_privacy_cx9_wp4.py::test_profile_unicode_maximum_is_kept_and_next_character_is_exact_field_error", "tests/makerspaces/test_membership_profile_remaining.py::test_profile_text_length_boundary_is_enforced_over_http", "tests/test_module_program_security_p11.py::test_a_member_cannot_edit_another_members_project"]},
        roles=["tests/test_module_program_security_p11.py::test_a_member_cannot_edit_another_members_project"],
    ),
    ("member-profile-achievement-detail", "DELETE"): E(
        "generic",
    ),
    ("member-profile-achievement-detail", "PATCH"): E(
        "generic",
    ),
    ("member-profile-achievements", "POST"): E(
        "generic",
    ),
    ("member-profile-handle", "DELETE"): E(
        "generic",
    ),
    ("member-profile-handle", "POST"): E(
        "generic",
    ),
    ("member-profile-image", "DELETE"): E(
        "generic",
        states={"live": ["tests/test_module_program_security_p11.py::test_a_malformed_project_id_does_not_delete_the_avatar", "tests/test_module_program_security_p11.py::test_the_presign_cap_does_not_block_clearing_an_image"]},
    ),
    ("member-profile-image", "POST"): E(
        "generic",
        states={"live": ["tests/p3_review8/test_gallery_and_image_owners.py::test_shared_image_owners_charge_once_and_keep_original_on_replay", "tests/test_module_program_security_p11.py::test_one_members_uploads_do_not_spend_anothers_budget", "tests/test_module_program_security_p11.py::test_the_member_image_presign_is_capped_per_member"]},
    ),
    ("member-profile-image", "PUT"): E(
        "generic",
        states={"live": ["tests/p3_review8/test_gallery_and_image_owners.py::test_shared_image_owners_charge_once_and_keep_original_on_replay", "tests/test_module_program_security_p11.py::test_a_profile_image_key_from_another_makerspace_is_refused"]},
        tenancy=["tests/test_module_program_security_p11.py::test_a_profile_image_key_from_another_makerspace_is_refused"],
    ),
    ("member-profile-project-import", "POST"): E(
        "generic",
    ),
    ("member-profile-timeline", "POST"): E(
        "generic",
    ),
    ("member-profile-timeline-detail", "DELETE"): E(
        "generic",
        states={"live": ["tests/profiles_contract/test_self_service.py::test_timeline_is_scoped_to_authenticated_membership"]},
    ),
    ("member-profile-timeline-detail", "PATCH"): E(
        "generic",
        states={"live": ["tests/profiles_contract/test_self_service.py::test_timeline_is_scoped_to_authenticated_membership"]},
    ),
    ("member-project", "DELETE"): E(
        "generic",
    ),
    ("member-project", "PATCH"): E(
        "generic",
    ),
    ("member-project-banner", "DELETE"): E(
        "generic",
    ),
    ("member-project-banner", "PUT"): E(
        "generic",
    ),
    ("member-project-block", "DELETE"): E(
        "generic",
        states={"live": ["tests/showcase/test_projects.py::test_teammate_can_leave_and_owner_can_remove"]},
    ),
    ("member-project-gallery", "POST"): E(
        "generic",
    ),
    ("member-project-gallery-image", "DELETE"): E(
        "generic",
    ),
    ("member-project-invite", "DELETE"): E(
        "generic",
    ),
    ("member-project-invite", "POST"): E(
        "generic",
    ),
    ("member-project-notices", "POST"): E(
        "generic",
        states={"live": ["tests/review_join/test_secfix_join.py::test_added_adult_gets_a_notice_and_can_clear_it"]},
    ),
    ("member-project-teammate", "DELETE"): E(
        "generic",
    ),
    ("member-project-teammates", "POST"): E(
        "generic",
    ),
    ("member-projects", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p1_constraints.py::test_additional_role_delete_revalidates_old_user", "tests/account_split/test_p1_constraints.py::test_additional_role_membership_reassignment_checks_both_users", "tests/account_split/test_p1_constraints.py::test_additional_role_rewrite_can_be_temporarily_invalid"], "closed_or_archived": ["tests/account_split/test_p4_backup_shells.py::test_ordinary_connection_cannot_reverse_a_retired_staff_shell", "tests/accounts/test_account_deletion.py::test_stage_a_cancels_open_applications_as_applicant", "tests/accounts/test_account_deletion_blockers.py::test_open_applications_are_closed_by_deletion_instead_of_becoming_blockers"]},
        roles=["tests/account_split/test_p1_constraints.py::test_additional_role_delete_revalidates_old_user", "tests/account_split/test_p1_constraints.py::test_additional_role_membership_reassignment_checks_both_users", "tests/account_split/test_p1_constraints.py::test_additional_role_rewrite_can_be_temporarily_invalid"],
        tenancy=["tests/account_split/test_sweep_g3_admin_scope.py::test_mixed_account_bulk_action_checks_only_actual_staff_tenants", "tests/account_split/test_sweep_g3_admin_scope.py::test_user_rows_and_plain_foreign_key_widgets_hide_inaccessible_staff", "tests/accounts/saved_details/test_foreign_census_cx9_wp4r3a.py::test_every_addressed_provider_method_has_identical_foreign_and_missing_refusals"],
    ),
    ("member-referrals", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_membership_j5.py::test_invitation_portal_contract_hides_unverified_or_other_space_invitations_and_claims", "tests/makerspaces/test_membership_j5.py::test_member_referral_route_enforces_enabled_capability_and_makerspace_scope"]},
        roles=["tests/makerspaces/test_membership_j5.py::test_member_referral_route_enforces_enabled_capability_and_makerspace_scope"],
        tenancy=["tests/makerspaces/test_membership_j5.py::test_invitation_portal_contract_hides_unverified_or_other_space_invitations_and_claims"],
    ),
    ("member-guest-invitation-accept", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_guest_staff_invites_2292.py::test_a_priced_offer_shows_its_price_and_is_owed_only_after_accepting"],
                "closed_or_archived": ["tests/makerspaces/test_guest_staff_invites_2292.py::test_an_address_nobody_confirmed_and_another_person_see_and_accept_nothing"]},
        roles=["tests/makerspaces/test_guest_staff_invites_2292.py::test_anonymous_callers_are_refused_on_every_invitation_route"],
        tenancy=["tests/makerspaces/test_guest_staff_invites_2292.py::test_an_address_nobody_confirmed_and_another_person_see_and_accept_nothing"],
    ),
    ("member-sponsored-invite-withdraw", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_guest_invites_2290.py::test_taking_back_answers_the_same_and_frees_the_place"],
                "closed_or_archived": ["tests/makerspaces/test_guest_invites_2290.py::test_a_guest_who_took_part_keeps_the_pass"]},
        roles=["tests/makerspaces/test_guest_staff_invites_2292.py::test_anonymous_callers_are_refused_on_every_invitation_route"],
        tenancy=["tests/makerspaces/test_guest_invites_2290.py::test_one_member_cannot_take_back_what_another_invited"],
    ),
    ("member-sponsored-guest-revoke", "POST"): E(
        "generic",
    ),
    ("member-sponsored-guests", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_guest_pass_api.py::test_sponsor_answers_202_whether_or_not_the_email_has_an_account"]},
    ),
    ("member-verification", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_member_verification_http.py::test_claim_session_is_explicitly_refused_on_verification", "tests/makerspaces/test_member_verification_http.py::test_delegate_cannot_verify_self_or_cross_tenant_target", "tests/makerspaces/test_member_verification_http.py::test_delegate_verifies_and_unverifies_with_member_session_without_staff_roster_access"], "closed_or_archived": ["tests/makerspaces/test_member_verification_http.py::test_verification_refuses_revoked_targets_lost_delegation_and_module_off"]},
        roles=["tests/makerspaces/test_member_verification_http.py::test_delegate_cannot_verify_self_or_cross_tenant_target", "tests/makerspaces/test_rbac_f6_cards.py::test_member_verification_route_accepts_manage_members"],
        tenancy=["tests/makerspaces/test_member_verification_http.py::test_delegate_cannot_verify_self_or_cross_tenant_target"],
    ),
}

from .makerspaces_gmem3 import apply as _gmem3; _gmem3(EDIT_FLOW_MATRIX)  # GAP-MEMBER3 (1150)  # noqa: E402,E702
