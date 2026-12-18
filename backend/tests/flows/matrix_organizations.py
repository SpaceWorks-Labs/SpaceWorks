"""Edit-flow registry for the `organizations` module (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

EDIT_FLOW_MATRIX = {
    ("admin-organization-detail", "DELETE"): E(
        "generic",
        states={"live": ["tests/organizations/test_self_governance.py::test_http_governance_positive_and_foreign_organization_refusal"]},
        tenancy=["tests/organizations/test_self_governance.py::test_http_governance_positive_and_foreign_organization_refusal"],
    ),
    ("admin-organization-detail", "PATCH"): E(
        "generic",
        states={"live": ["tests/events/test_event_partners_audience.py::test_discoverability_is_off_by_default_and_owner_toggled", "tests/organizations/test_cross_audit_connections_cx9_wp4.py::test_organization_profile_maximum_and_next_character_keep_exact_field_error"]},
    ),
    ("admin-organization-invitation-revoke", "DELETE"): E(
        "generic",
        states={"closed_or_archived": ["tests/organizations/test_cross_audit_invitation_lifecycle_cx9_wp4.py::test_closed_or_unbacked_invitation_never_grants_authority"], "live": ["tests/organizations/test_governance_invitations.py::test_suspended_membership_is_not_reactivated_and_revocation_wins_before_redeem"]},
    ),
    ("admin-organization-invitations", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_invitation_credential_quota_r30_cx11a.py::test_own_invitation_failure_cannot_recover_on_platform_without_one_fresh_slot", "tests/events/test_invitation_credential_quota_r30_cx11a.py::test_queued_invitation_rechecks_platform_reservation_after_claim_before_transport", "tests/events/test_invitation_reserved_optout_r32_cx11a.py::test_reserved_platform_invitation_readmits_live_optin_without_a_second_slot"], "closed_or_archived": ["tests/organizations/test_cross_audit_invitation_lifecycle_cx9_wp4.py::test_closed_or_unbacked_invitation_never_grants_authority", "tests/organizations/test_governance_invitations.py::test_malformed_unknown_and_expired_tokens_have_stable_statuses"]},
        roles=["tests/events/test_invitation_credential_quota_r30_cx11a.py::test_own_invitation_failure_cannot_recover_on_platform_without_one_fresh_slot", "tests/organizations/test_cross_audit_invitation_lifecycle_cx9_wp4.py::test_another_browser_session_cannot_borrow_recent_governance_proof", "tests/organizations/test_governance_invitations.py::test_inviter_cannot_escalate_and_redeem_rechecks_changed_grants"],
    ),
    ("admin-organization-links", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_reauthentication_api_links.py::test_link_api_writes_require_recent_session_proof", "tests/accounts/test_reauthentication_api_links.py::test_recent_proof_does_not_allow_non_superadmin_to_link", "tests/organizations/test_self_creation.py::test_http_policy_and_creation_do_not_grant_tenant_authority"]},
        tenancy=["tests/organizations/test_self_creation.py::test_http_policy_and_creation_do_not_grant_tenant_authority"],
    ),
    ("admin-organization-list", "POST"): E(
        "generic",
        states={"live": ["tests/organizations/test_admin_create_link.py::test_create_is_superadmin_only_and_audited", "tests/organizations/test_organization_role_conditions_246.py::test_a_duplicate_slug_is_a_400_and_one_organization_stands", "tests/organizations/test_organization_role_conditions_246.py::test_anonymous_is_refused_on_every_organization_admin_route"]},
        roles=["tests/organizations/test_organization_role_conditions_246.py::test_a_duplicate_slug_is_a_400_and_one_organization_stands", "tests/organizations/test_organization_role_conditions_246.py::test_anonymous_is_refused_on_every_organization_admin_route", "tests/organizations/test_organization_role_conditions_246.py::test_create_validation_rejects_missing_or_malformed_fields"],
    ),
    ("admin-organization-resubmit", "POST"): E(
        "generic",
        states={"live": ["tests/organizations/test_review_census_cx9_wp4r3b.py::test_resubmit_from_every_standing_preserves_history_on_forbidden_transition"]},
        roles=["tests/organizations/test_review_census_cx9_wp4r3b.py::test_resubmit_from_every_standing_preserves_history_on_forbidden_transition"],
    ),
    ("admin-organization-review", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/organizations/test_governance_hard_rules_cx9_recon.py::test_platform_review_refuses_a_missing_or_expired_proof_exactly"], "live": ["tests/organizations/test_review_census_cx9_wp4r3b.py::test_every_review_state_decision_pair_changes_once_or_refuses_without_writes", "tests/organizations/test_review_census_cx9_wp4r3b.py::test_review_provider_failure_cannot_undo_the_decision"]},
        roles=["tests/organizations/test_review_census_cx9_wp4r3b.py::test_review_provider_failure_cannot_undo_the_decision"],
    ),
    ("auth-organization-invitation-redeem", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/organizations/test_cross_audit_invitation_lifecycle_cx9_wp4.py::test_closed_or_unbacked_invitation_never_grants_authority", "tests/organizations/test_governance_invitations.py::test_malformed_unknown_and_expired_tokens_have_stable_statuses"], "live": ["tests/organizations/test_cross_audit_invitation_lifecycle_cx9_wp4.py::test_invitation_expiry_bounds_and_http_redemption_replay", "tests/organizations/test_governance_invitations.py::test_inviter_cannot_escalate_and_redeem_rechecks_changed_grants", "tests/organizations/test_governance_invitations.py::test_redeem_is_single_use_and_creates_exact_authority_projection"]},
        roles=["tests/organizations/test_governance_invitations.py::test_inviter_cannot_escalate_and_redeem_rechecks_changed_grants"],
    ),
    ("auth-organizations-self-service", "POST"): E(
        "generic",
        states={"live": ["tests/organizations/test_self_creation.py::test_creation_refuses_makerspace_custom_origin", "tests/organizations/test_self_creation.py::test_http_policy_and_creation_do_not_grant_tenant_authority"]},
        tenancy=["tests/organizations/test_self_creation.py::test_http_policy_and_creation_do_not_grant_tenant_authority"],
    ),
    ("member-organization-leave", "POST"): E(
        "generic",
        states={"live": ["tests/makerspaces/test_native_member_account_routes_1095.py::test_leave_post_conceals_a_foreign_organization_exactly_like_a_missing_one"], "closed_or_archived": ["tests/organizations/test_governance_hard_rules_cx9_recon.py::test_member_leave_refuses_a_missing_or_expired_proof_exactly"]},
        tenancy=["tests/makerspaces/test_native_member_account_routes_1095.py::test_leave_post_conceals_a_foreign_organization_exactly_like_a_missing_one"],
    ),
}

from .makerspaces_gmem3 import apply as _gmem3; _gmem3(EDIT_FLOW_MATRIX)  # GAP-MEMBER3 (1150)  # noqa: E402,E702
