"""Edit-flow registry for the `makerspaces` module (part 3/3) (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("member-volunteer-hours", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_volunteer_credit_conditions_246.py::test_a_decision_is_made_once_audited_once_and_replay_is_409", "tests/makerspaces/test_volunteer_credit_conditions_246.py::test_another_spaces_manager_and_entries_are_isolated", "tests/makerspaces/test_volunteer_credit_conditions_246.py::test_every_volunteer_route_is_404_while_the_capability_is_off_and_nothing_is_written"]},
        roles=["tests/makerspaces/test_volunteer_credit_conditions_246.py::test_every_volunteer_route_is_404_while_the_capability_is_off_and_nothing_is_written", "tests/makerspaces/test_volunteer_credit_conditions_246.py::test_non_member_cannot_log_hours_and_member_cannot_decide_their_own_entry"],
        tenancy=["tests/makerspaces/test_volunteer_credit_conditions_246.py::test_another_spaces_manager_and_entries_are_isolated", "tests/makerspaces/test_volunteer_credit_conditions_246.py::test_every_volunteer_route_is_404_while_the_capability_is_off_and_nothing_is_written"],
    ),
    ("member-waiver-accept", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_claim_session_contract_p7.py::test_claim_session_cannot_accept_a_waiver", "tests/makerspaces/test_membership_module_gating.py::test_member_waiver_read_and_accept_are_core_but_community_surfaces_stay_gated", "tests/makerspaces/test_membership_waiver_remaining.py::test_publish_supersedes_once_duplicate_version_refuses_and_acceptance_audits_current_version"]},
        roles=["tests/accounts/test_claim_session_contract_p7.py::test_claim_session_cannot_accept_a_waiver"],
    ),
    ("membership-invitation-claim", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_membership_gating_a7_end_to_end.py::test_a_community_invitation_stops_being_claimable_when_the_module_goes_off", "tests/makerspaces/test_membership_gating_a7_end_to_end.py::test_historical_staff_invitation_cannot_grant_staff_roles_through_community_claim_or_approval", "tests/makerspaces/test_membership_j2.py::test_invitation_discovery_is_verified_email_owner_safe_and_claims_by_outcome"]},
        roles=["tests/makerspaces/test_membership_gating_a7_end_to_end.py::test_historical_staff_invitation_cannot_grant_staff_roles_through_community_claim_or_approval"],
        tenancy=["tests/makerspaces/test_membership_j5.py::test_invitation_portal_contract_hides_unverified_or_other_space_invitations_and_claims"],
    ),
    ("membership-invitation-claim-legacy", "POST"): E(
        "generic",
    ),
    ("membership-request-resubmit", "PATCH"): E(
        "generic",
        states={"live": ["tests/parity_0120/o_b2/test_changes_loop.py::test_the_admin_and_member_routes_round_trip"]},
    ),
    ("organization-public-page-asset", "DELETE"): E(
        "generic",
    ),
    ("organization-public-page-assets", "POST"): E(
        "generic",
    ),
    ("organization-public-page-editor", "PUT"): E(
        "generic",
        states={"live": ["tests/public_pages/test_l3_lifecycle.py::test_global_editor_does_not_inherit_frozen_linked_tenant"]},
        tenancy=["tests/public_pages/test_l3_lifecycle.py::test_global_editor_does_not_inherit_frozen_linked_tenant"],
    ),
    ("organization-public-page-handle", "DELETE"): E(
        "generic",
    ),
    ("organization-public-page-handle", "PUT"): E(
        "generic",
    ),
    ("organization-public-page-preview", "POST"): E(
        "generic",
    ),
    ("organization-public-page-publish", "POST"): E(
        "generic",
    ),
    ("organization-public-page-unpublish", "POST"): E(
        "generic",
    ),
    ("public-invitation-request", "POST"): E(
        "generic",
        states={"live": ["tests/account_split/test_p2_mfa_device.py::test_native_old_password_cannot_pass_a_concurrent_reset", "tests/accounts/saved_details/test_concurrency.py::test_shared_event_account_fence_blocks_exclusive_key_revocation", "tests/accounts/saved_details/test_concurrency.py::test_two_intents_with_same_base_apply_once_and_preserve_newer_value"], "closed_or_archived": ["tests/events/programme/integration/test_g2a_postgres_races.py::test_event_cancellation_racing_rsvp_never_leaves_live_admission", "tests/events/programme/judging/test_postgres_fences.py::test_closed_tenant_fence_wins_before_event_row_is_acquired", "tests/events/test_lane_d_broadcast_lock_order.py::test_cancellation_and_worker_use_tenant_before_campaign"]},
        roles=["tests/account_split/test_p2_mfa_device.py::test_native_old_password_cannot_pass_a_concurrent_reset", "tests/accounts/test_account_deletion_races.py::test_two_last_authorities_cannot_depart_together", "tests/accounts/test_mfa_concurrency.py::test_token_minting_waits_for_enrollment_and_cannot_adopt_an_unproven_version"],
        tenancy=["tests/events/programme/integration/test_g2a_postgres_races.py::test_tenant_fence_blocks_before_any_event_lock", "tests/events/programme/judging/test_postgres_fences.py::test_closed_tenant_fence_wins_before_event_row_is_acquired", "tests/events/test_lane_d_broadcast_lock_order.py::test_cancellation_and_worker_use_tenant_before_campaign"],
    ),
    ("public-membership-request", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_l4_desk.py::test_bulk_decide_handles_each_request_on_its_own", "tests/makerspaces/test_l4_desk.py::test_invite_link_admits_to_an_invite_only_space_until_used_up", "tests/makerspaces/test_l4_desk.py::test_public_plans_and_the_plan_choice_on_join"], "closed_or_archived": ["tests/makerspaces/test_member_card_gaps.py::test_a_live_card_of_a_revoked_membership_scans_as_inactive", "tests/makerspaces/test_member_card_gaps.py::test_reprint_keeps_the_qr_and_a_revoked_card_cannot_print", "tests/makerspaces/test_member_card_replacement.py::test_a_lost_card_is_revoked_and_a_fresh_one_issued"]},
        roles=["tests/makerspaces/test_member_card_gaps.py::test_reprint_keeps_the_qr_and_a_revoked_card_cannot_print", "tests/makerspaces/test_membership_lifecycle_remaining.py::test_join_refuses_inactive_or_restricted_identity_with_403", "tests/money_modes/test_free_paid_matrix.py::test_a_term_whose_debt_cannot_be_recorded_is_not_opened"],
        tenancy=["tests/makerspaces/test_member_card_gaps.py::test_a_photo_key_from_another_makerspace_is_refused", "tests/tenant_migration/test_source_gate.py::test_scoped_refusal_never_becomes_a_deployment_wide_423", "tests/tenant_migration/test_source_gate.py::test_unknown_public_tenant_does_not_replace_the_view_outcome"],
    ),
    ("website-origins", "PUT"): E(
        "generic",
        states={"live": ["tests/events/test_website_infrastructure.py::test_embed_settings_tenant_authority_origin_scope_and_audit"]},
        tenancy=["tests/events/test_website_infrastructure.py::test_embed_settings_tenant_authority_origin_scope_and_audit"],
    ),
}

from .makerspaces_gmem3 import apply as _gmem3; _gmem3(EDIT_FLOW_MATRIX)  # GAP-MEMBER3 (1150)  # noqa: E402,E702
