"""FLOW-PLATFORM promotion of the seeded `admin_api` platform / space / financial routes (decision 1150).

The matrix files `matrix_admin_api*.py` own the KEYS; each calls ``apply(EDIT_FLOW_MATRIX)`` at its end, which replaces
the heuristic GENERATED-SEED entry of every key listed here with the reviewed evidence below. Every node id is an
existing test; the role and foreign-id proofs for superadmin-only routes come from the table driven tests in
``tests/r2_superadmin_local/test_flow_audit_platform_roles.py`` (exact status per route, no set membership).
This module is not named ``matrix_*`` so the guard does not load it as a registry.
"""
from __future__ import annotations

from .matrix_kit import E

_R = "tests/r2_superadmin_local/test_flow_audit_platform_roles.py::"
_MK = "tests/makerspaces/"
_PAY = "tests/payments/"
_SUPER = [_R + "test_no_built_in_role_reaches_a_platform_only_write",
          _R + "test_anonymous_is_refused_on_every_platform_only_write",
          _R + "test_a_member_is_refused_on_every_platform_only_write",
          "tests/admin_api/test_defects_593_d07_r2.py::test_superadmin_only_writes_carry_the_active_superadmin_class",
          "tests/admin_api/test_defects_593_d07_r2.py::test_a_space_manager_cannot_reach_the_superadmin_writes"]
_SPACE_TEN = [_R + "test_a_foreign_space_id_answers_exactly_like_an_unknown_one"]
_GLOBAL = {"tenancy": "The platform superadmin addresses any row by design; every other actor is refused on every id by the role family."}
_AR = _MK + "test_archive_requests.py::"
_SD = "tests/test_subdomain_approval.py::"
_SR = "tests/test_subdomain_requests.py::"
_SEC = _MK + "test_security_settings.py::"


def _lc(live, closed):
    return {"live": list(live), "closed_or_archived": list(closed)}


EVIDENCE = {
    ("admin-api-key-requests", "POST"): E(
        "generic",
        states=_lc(["tests/test_admin_api.py::test_member_can_request_api_key_without_secret_exposure"],
                   ["tests/test_api_key_resolution_notifications_w0.py::test_resolution_obeys_module_and_quota_blocks",
                    "tests/apiclients/test_key_lifecycle_quotas_cx7_p4a.py::test_key_approval_max_next_preserves_pending_request_and_audit"]),
        roles=["tests/test_admin_api.py::test_member_cannot_request_api_key_for_other_makerspace"],
        tenancy=["tests/test_admin_api.py::test_member_cannot_request_api_key_for_other_makerspace"]),
    ("admin-financial-year", "PUT"): E(
        "generic",
        states=_lc([_MK + "test_financial_year.py::test_space_manager_changes_it_with_two_audit_rows"],
                   [_MK + "test_financial_year.py::test_invalid_month_is_refused"]),
        roles=[_MK + "test_financial_year.py::test_it_is_never_delegable_to_a_members_manager"], tenancy=_SPACE_TEN),
    ("admin-makerspace-archive-request-withdraw", "POST"): E(
        "generic",
        states=_lc([_AR + "test_space_manager_can_create_list_and_withdraw_archive_request"],
                   [_AR + "test_withdraw_then_recreate_is_limited_by_per_space_cooldown",
                    _AR + "test_approve_archives_and_decline_keeps_space_live"]),
        roles=["tests/makerspaces/test_archive_request_admin.py::test_control_decline_action_requires_and_records_note", *_SPACE_TEN],
        tenancy=_SPACE_TEN),
    ("admin-makerspace-archive-requests", "POST"): E(
        "generic",
        states=_lc([_AR + "test_space_manager_can_create_list_and_withdraw_archive_request",
                    _AR + "test_hidden_space_can_request_archival"],
                   [_AR + "test_direct_archive_auto_approves_pending_request",
                    _MK + "test_archive_request_constraints.py::test_pending_unique_integrity_error_is_returned_as_a_typed_conflict"]),
        roles=[_AR + "test_space_manager_can_create_list_and_withdraw_archive_request"], tenancy=_SPACE_TEN),
    ("admin-makerspace-domain-settings", "PATCH"): E(
        "generic",
        states=_lc(["tests/fixed_roles/test_domain_settings.py::test_event_manager_reads_and_toggles_event_switches_and_is_audited"],
                   ["tests/fixed_roles/test_domain_settings.py::test_prerequisite_features_and_modules_are_enforced",
                    "tests/fixed_roles/test_domain_settings.py::test_foreign_keys_modules_and_money_switches_are_refused"]),
        roles=["tests/fixed_roles/test_domain_settings.py::test_member_and_handover_are_refused_on_every_domain",
               "tests/admin_api/test_defects_593_d07_r2.py::test_domain_settings_get_and_patch_refuse_standing_without_the_action_with_403"],
        tenancy=["tests/fixed_roles/test_domain_settings.py::test_space_manager_reaches_every_domain_and_other_spaces_stay_hidden", *_SPACE_TEN]),
    ("admin-makerspace-payment-connect-onboard", "POST"): E(
        "generic",
        states=_lc([_PAY + "test_connect.py::test_connect_onboarding_uses_fixed_redirect_and_stores_only_hashed_state",
                    _PAY + "test_connect.py::test_connect_callback_consumes_state_stores_account_and_rejects_replay"],
                   [_PAY + "test_connect_corrective.py::test_callback_rejects_actor_after_membership_is_revoked",
                    _PAY + "test_connect_corrective.py::test_callback_cannot_replace_account_with_pending_payments"]),
        roles=[_PAY + "test_connect_corrective.py::test_callback_rejects_actor_after_membership_is_revoked"],
        tenancy=[_PAY + "test_connect_configuration_conditions.py::test_self_host_platform_settings_and_onboarding_return_404", *_SPACE_TEN]),
    ("admin-makerspace-payment-settings", "PATCH"): E(
        "generic",
        states=_lc([_PAY + "test_payment_settings.py::test_space_manager_updates_raw_credentials_without_secret_leakage"],
                   [_PAY + "test_raw_credential_session_liveness.py::test_raw_rotation_persists_authoritatively_closed_terminal_session",
                    _PAY + "test_payment_settings.py::test_webhook_secret_change_is_blocked_while_provider_session_is_pending"]),
        roles=[_MK + "test_settings_authority.py::test_security_and_finance_settings_are_never_delegated"], tenancy=_SPACE_TEN),
    ("admin-makerspace-provision-subdomain", "POST"): E(
        "generic",
        states=_lc(["tests/test_saas_hosting.py::test_provision_subdomain_sets_verified_platform_domain"],
                   ["tests/test_saas_hosting.py::test_provision_subdomain_rejects_reserved_label",
                    "tests/test_saas_hosting.py::test_provision_subdomain_rejects_case_insensitive_collision",
                    "tests/test_hosting_conditions.py::test_provisioning_a_subdomain_on_a_self_hosted_box_is_refused"]),
        roles=["tests/test_saas_hosting.py::test_provision_subdomain_endpoint_requires_superadmin"], tenancy=_SPACE_TEN),
    ("admin-makerspace-security-lock", "DELETE"): E(
        "generic",
        states=_lc([_SEC + "test_superadmin_cannot_loosen_below_own_lock_until_unlocked"],
                   [_SEC + "test_lock_requires_superadmin_and_reauth"]),
        roles=[_SEC + "test_lock_requires_superadmin_and_reauth"], tenancy=_SPACE_TEN),
    ("admin-makerspace-security-lock", "PUT"): E(
        "generic",
        states=_lc([_SEC + "test_lock_forces_on_and_space_manager_cannot_loosen"],
                   [_SEC + "test_boolean_lock_floor_must_be_true_and_unknown_keys_refused",
                    _SEC + "test_archived_space_is_refused"]),
        roles=[_SEC + "test_lock_requires_superadmin_and_reauth"], tenancy=_SPACE_TEN),
    ("admin-makerspace-security-settings", "PATCH"): E(
        "generic",
        states=_lc([_SEC + "test_space_manager_reads_and_changes_with_audit", _SEC + "test_noop_change_records_nothing"],
                   [_SEC + "test_archived_space_is_refused", _SEC + "test_change_requires_recent_reauthentication"]),
        roles=[_SEC + "test_module_managers_and_other_spaces_are_refused"],
        tenancy=[_SEC + "test_module_managers_and_other_spaces_are_refused", *_SPACE_TEN]),
    ("admin-makerspace-subdomain-request", "POST"): E(
        "generic",
        states=_lc([_SR + "test_manager_can_create_managed_subdomain_request"],
                   [_SR + "test_second_pending_request_for_same_makerspace_is_rejected",
                    _SR + "test_already_provisioned_makerspace_cannot_request_another_subdomain",
                    _SR + "test_self_host_rejects_subdomain_request_without_creating_row"]),
        roles=["tests/test_hosting_conditions.py::test_a_subdomain_request_is_audited_and_refused_to_non_managers"],
        tenancy=[_SR + "test_manager_cannot_request_subdomain_for_another_makerspace", *_SPACE_TEN]),
    ("admin-makerspaces", "POST"): E(
        "generic",
        states=_lc([_MK + "test_creation_wizard.py::test_creation_profile_modules_and_first_staff_are_audited_and_delivery_follows_commit"],
                   [_MK + "test_creation_wizard.py::test_invalid_setup_never_creates_a_makerspace_or_invitation",
                    _MK + "test_creation_wizard.py::test_invitation_feature_off_rolls_back_creation_and_never_delivers"]),
        na={"tenancy": "Creates a new space: there is no tenant id in the path to swap."},
        roles=["tests/organizations/test_owner_creation_api.py::test_staff_invalid_body_is_forbidden_before_serializer_validation"]),
    ("admin-platform-api-key-request-approve", "POST"): E(
        "generic",
        states=_lc(["tests/control_restructure_local/test_console_parity_api.py::test_api_key_requests_are_issued_once_with_the_secret_and_audited",
                    "tests/apiclients/test_key_lifecycle_quotas_cx7_p4a.py::test_key_approval_max_next_preserves_pending_request_and_audit"],
                   ["tests/control_restructure_local/test_console_parity_api.py::test_api_key_requests_are_issued_once_with_the_secret_and_audited"]),
        na=_GLOBAL, roles=_SUPER),
    ("admin-platform-api-key-request-reject", "POST"): E(
        "generic",
        states=_lc(["tests/control_restructure_local/test_console_parity_api.py::test_api_key_requests_are_issued_once_with_the_secret_and_audited"],
                   ["tests/control_restructure_local/test_console_parity_api.py::test_api_key_requests_are_issued_once_with_the_secret_and_audited"]),
        na=_GLOBAL, roles=_SUPER),
    ("admin-platform-archive-request-approve", "POST"): E(
        "generic",
        states=_lc([_AR + "test_approve_archives_and_decline_keeps_space_live"],
                   ["tests/makerspaces/test_archive_request_admin.py::test_control_approve_action_confirms_impact_before_archiving",
                    _AR + "test_direct_archive_auto_approves_pending_request"]),
        na=_GLOBAL, roles=_SUPER),
    ("admin-platform-archive-request-decline", "POST"): E(
        "generic",
        states=_lc([_AR + "test_approve_archives_and_decline_keeps_space_live"],
                   [_AR + "test_decline_requires_a_resolution_note",
                    "tests/control_restructure_local/test_console_parity_api.py::test_an_archive_request_decline_needs_a_note"]),
        na=_GLOBAL, roles=_SUPER),
    ("admin-platform-email-settings", "PATCH"): E(
        "generic",
        states=_lc(["tests/test_password_reset_self_service.py::test_platform_email_settings_superadmin_only_and_write_only_password"],
                   ["tests/test_cloud_platform_permissions.py::test_platform_routes_refuse_managers_members_and_anonymous"]),
        na={"tenancy": "Deployment-level settings row; there is no tenant id in the path."}, roles=_SUPER),
    ("admin-platform-payment-settings", "PATCH"): E(
        "generic",
        states=_lc([_PAY + "test_payment_settings.py::test_superadmin_updates_platform_connect_settings_without_secret_leakage"],
                   [_PAY + "test_platform_payment_settings_validation.py::test_api_blocks_platform_credential_mutation_with_pending_connect_session",
                    _PAY + "test_platform_payment_settings_validation.py::test_api_preserves_omitted_platform_credentials_with_pending_session"]),
        na={"tenancy": "Deployment-level settings row; there is no tenant id in the path."}, roles=_SUPER),
    ("admin-platform-social-auth-settings", "PATCH"): E(
        "generic",
        states=_lc(["tests/accounts/test_github_auth.py::test_settings_patch_encrypts_and_audits_without_secret_values"],
                   ["tests/accounts/test_github_auth.py::test_settings_patch_refuses_github_only_lockout"]),
        na={"tenancy": "Deployment-level settings row; there is no tenant id in the path."},
        roles=["tests/test_social_settings_api_lockout.py::test_a_non_superadmin_cannot_reach_the_settings", *_SUPER]),
    ("admin-platform-subdomain-request-approve", "POST"): E(
        "generic",
        states=_lc([_SD + "test_approve_provisions_platform_subdomain_and_records_decision"],
                   [_SD + "test_approve_skips_already_decided_request", _SD + "test_approve_rolls_back_when_label_was_taken_after_request",
                    _SD + "test_approve_skips_makerspace_that_already_has_platform_subdomain"]),
        na=_GLOBAL, roles=_SUPER),
    ("admin-platform-subdomain-request-reject", "POST"): E(
        "generic",
        states=_lc([_SD + "test_reject_records_decision_without_provisioning_domain"],
                   [_SD + "test_approve_skips_already_decided_request"]),
        na=_GLOBAL, roles=_SUPER),
    ("admin-space-pack", "POST"): E(
        "generic",
        states=_lc([_MK + "test_space_pack_api.py::test_admission_import_keeps_existing_editor_bounds"],
                   [_MK + "test_space_pack_api.py::test_apply_service_refuses_a_frozen_tenant_before_any_write",
                    _MK + "test_space_pack_api.py::test_unknown_version_and_checksum_refusals_do_not_write"]),
        roles=[_MK + "test_space_pack_api.py::test_space_manager_own_scope_and_suspended_accounts_are_refused",
               "tests/admin_api/test_pack_census_cx9_wp1r3d.py::test_every_pack_method_enforces_builtin_role_and_platform_profile_boundary"],
        tenancy=_SPACE_TEN),
    ("admin-space-pack-profiles", "POST"): E(
        "generic",
        states=_lc([_MK + "test_space_pack_api.py::test_create_makerspace_applies_saved_profile_in_creation_transaction"],
                   [_MK + "test_space_pack_api.py::test_saved_profiles_refuse_missing_references_and_contradictory_policy_aliases"]),
        na=_GLOBAL, roles=[_MK + "test_space_pack_api.py::test_platform_profiles_are_superadmin_only_paginated_and_not_tenant_dump_data", *_SUPER]),
    ("makerspace-verify-domain", "POST"): E(
        "generic",
        states=_lc(["tests/test_r1_authz_races.py::test_domain_verification_still_verifies_for_a_live_manager",
                    "tests/test_domain_verification.py::test_verify_domain_marks_verified_when_token_present"],
                   ["tests/test_r1_authz_races.py::test_domain_verification_refuses_when_manager_is_revoked_after_lookup",
                    "tests/test_domain_verification.py::test_verify_domain_marks_failed_when_token_absent"]),
        roles=["tests/test_domain_verification.py::test_verify_endpoint_manage_makerspace_gating"], tenancy=_SPACE_TEN),
}


def apply(matrix):
    """Replace the seeded entry of every key of this module that lives in ``matrix``."""
    for key, entry in EVIDENCE.items():
        if key in matrix:
            matrix[key] = entry
