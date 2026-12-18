"""GAP-MEMBER3C evidence (decisions 1150, 1169, 1205): the remainder of the makerspaces module.

Called from the end of ``evidence_gm3x.apply`` (that file is at the 300-line ceiling). Every node id is an existing test;
``merge`` only adds to a key a matrix file owns. The `/control/` actions follow the allowed_rows/refused_rows pattern of
GAP-MEMBER2B: the superuser's accepted rows change, the refused rows stay, and anyone without the superuser session is
redirected (anonymous) or answered 403 (member, Space Manager of the very space).
"""
from __future__ import annotations

from .evidence_merge import merge

_T = "tests/makerspaces/"
_AS = "tests/space_controls/test_flow_archive_subdomain_actions_gm3y.py::"
_AS_ROLES = _AS + "test_every_archive_and_subdomain_action_redirects_anonymous_and_answers_member_and_space_manager_403_with_no_change"
_NA = "The operator picks rows in the platform-wide changelist and holds platform authority; no tenant boundary is crossed."
_AS_APPROVE = _AS + "test_approve_and_provision_provisions_a_pending_label_and_skips_a_decided_request"
_AS_RESERVED = _AS + "test_approve_and_provision_refuses_a_reserved_label_and_leaves_the_request_pending"
_AS_REJECT = _AS + "test_reject_selected_rejects_a_pending_request_once_and_skips_a_decided_one"
_ACTIONS = {
    "makerspace.approve_archive_requests": "test_approve_archive_requests_archives_only_the_space_with_a_pending_request_and_a_repeat_changes_nothing",
    "makerspace.decline_archive_requests": "test_decline_archive_requests_needs_a_note_keeps_the_space_and_resolves_once",
    "makerspacearchiverequest.approve_selected": "test_approve_selected_archives_a_pending_request_and_refuses_one_that_is_already_decided",
    "makerspacearchiverequest.decline_selected": "test_decline_selected_needs_a_note_and_refuses_a_request_that_is_already_decided",
}
SPEC = {("control-action", "makerspaces." + key): {"states": {"allowed_rows": [_AS + node], "refused_rows": [_AS + node]},
                                                  "roles": [_AS_ROLES], "na": {"tenancy": _NA}} for key, node in _ACTIONS.items()}
SPEC[("control-action", "makerspaces.subdomainrequest.approve_and_provision")] = {
    "states": {"allowed_rows": [_AS_APPROVE], "refused_rows": [_AS_APPROVE, _AS_RESERVED]}, "roles": [_AS_ROLES], "na": {"tenancy": _NA}}
SPEC[("control-action", "makerspaces.subdomainrequest.reject_selected")] = {
    "states": {"allowed_rows": [_AS_REJECT], "refused_rows": [_AS_REJECT]}, "roles": [_AS_ROLES], "na": {"tenancy": _NA}}

_SA = _T + "test_flow_space_admin_edits_gm3y.py::"
_PURGE_PAGE = _SA + "test_the_control_capability_purge_page_refuses_a_mismatch_and_a_switched_on_key_then_purges_once"
_PAGES = _SA + "test_the_control_pages_answer_an_unknown_space_a_space_manager_and_anonymous_alike_with_no_change"
_STAFF_PAGE = _SA + "test_the_control_staff_invitation_page_sends_one_invitation_and_refuses_a_bad_email_or_role_or_a_space_without_email"
_SECURITY_PAGE = _SA + "test_the_control_security_page_sets_locks_and_unlocks_once_each_and_refuses_the_rest_with_exact_messages"
_API_PURGE = _SA + "test_the_platform_purge_refuses_a_mismatch_a_switched_on_key_and_an_unknown_key_then_deletes_once"
_CARD_SCAN = _SA + "test_a_staffed_card_scan_checks_the_holder_in_once_and_refuses_a_short_unknown_or_foreign_scan"
for _name, _node in (("capability_purge", _PURGE_PAGE), ("create_staff_account", _STAFF_PAGE), ("security", _SECURITY_PAGE)):
    SPEC[(f"makerspaces_makerspace_{_name}", "*")] = {
        "states": {"live": [_node], "closed_or_archived": [_node, _PAGES]}, "roles": [_PAGES], "tenancy": [_PAGES]}
SPEC[("admin-platform-space-capability-purge", "POST")] = {"states": {"live": [_API_PURGE]}}
SPEC[("admin-member-card-presence", "POST")] = {"states": {"live": [_CARD_SCAN]}}

_K = _T + "test_flow_kiosk_station_credentials_gm3y.py::"
_K_OUT = _K + "test_operator_sign_out_revokes_the_lease_once_and_a_second_sign_out_is_the_uniform_403"
_K_REFUSED = _K + "test_a_lease_is_refused_when_it_is_missing_garbled_anothers_or_the_cookie_is_missing_and_nothing_is_revoked"
_K_FOREIGN = _K + "test_a_foreign_station_and_an_unknown_token_answer_the_lease_and_session_deletes_exactly_alike"
_K_CLOSED = _K + "test_a_closed_session_refuses_both_deletes_and_a_disabled_station_cannot_be_signed_out_of"
_K_ORIGIN = _K + "test_session_delete_needs_the_exact_origin_and_the_station_cookie"
SPEC[("kiosk-station-operator-lease", "DELETE")] = {
    "states": {"live": [_K_OUT], "closed_or_archived": [_K_CLOSED]}, "roles": [_K_REFUSED], "tenancy": [_K_FOREIGN]}
SPEC[("kiosk-station-session", "DELETE")] = {
    "states": {"closed_or_archived": [_K_CLOSED]}, "roles": [_K_ORIGIN], "tenancy": [_K_FOREIGN]}

_PA = "tests/public_pages/test_flow_page_assets_gm3y.py::"
_PA_SPACE = _PA + "test_the_makerspace_asset_is_uploaded_listed_and_deleted_once_and_bad_uploads_change_nothing"
_PA_ORG = _PA + "test_an_organization_governor_runs_the_whole_page_lifecycle_with_exact_statuses_and_versions"
_ORG_CONTRACT = ("tests/flows/test_space_route_sweep_gm3x.py::"
                 "test_a_stranger_gets_403_on_a_real_organization_and_404_on_an_unknown_one_on_the_page_builder")
SPEC[("makerspace-public-page-assets", "POST")] = {"states": {"live": [_PA_SPACE]}}
SPEC[("makerspace-public-page-asset", "DELETE")] = {"states": {"live": [_PA_SPACE]}}
for _n, _v in (("assets", "POST"), ("asset", "DELETE"), ("handle", "PUT"), ("handle", "DELETE"), ("preview", "POST"),
               ("publish", "POST"), ("unpublish", "POST")):
    # Decisions 1066 and 1205: a real organization's page exists publicly, so a stranger's 403 reveals nothing.
    SPEC[(f"organization-public-page-{_n}", _v)] = {"states": {"live": [_PA_ORG]}, "tenancy": [_ORG_CONTRACT]}

_P = "tests/parity_0120/profile_2/"
_PF = _P + "test_member_profile_flows_gm3y.py::"
_PF_PATCH = _PF + "test_patch_changes_only_the_named_fields_and_each_write_is_one_audit_row_with_keys_only"
_PF_REFUSED = _PF + "test_a_refused_put_or_patch_leaves_the_profile_and_the_audit_log_untouched"
_PF_PLATFORM = _PF + "test_a_platform_account_is_refused_the_exact_403_and_no_profile_is_created"
_MC = _T + "test_flow_member_claims_gm3y.py::"
_CLAIM = _MC + "test_the_invitation_claim_is_200_once_and_a_foreign_unverified_repeated_or_archived_claim_is_the_missing_404"
_LEGACY = _MC + "test_the_legacy_accept_invitation_alias_behaves_exactly_like_the_claim_route"
_RESUBMIT = _MC + "test_resubmit_is_refused_until_changes_are_requested_then_200_once_and_a_stranger_is_the_missing_404"
SPEC.update({
    ("member-global-profile", "PATCH"): {"states": {"live": [_PF_PATCH], "closed_or_archived": [_PF_REFUSED, _PF_PLATFORM]}},
    ("member-global-profile", "PUT"): {"states": {"closed_or_archived": [_PF_REFUSED, _PF_PLATFORM]}},
    ("member-global-profile-project-import", "POST"): {"states": {"closed_or_archived": [
        _P + "test_real_results.py::test_a_submission_that_is_not_submitted_cannot_be_imported"]}},
    ("member-profile-project-import", "POST"): {"states": {"live": [
        _PF + "test_the_per_space_import_alias_copies_the_callers_own_submission_once_and_refuses_everyone_else"]}},
    ("member-sponsored-guest-revoke", "POST"): {"states": {"live": [
        _MC + "test_a_sponsor_withdraws_a_guest_pass_once_and_someone_elses_pass_is_the_missing_404"]}},
    ("member-account-renewal-photo", "POST"): {"states": {"live": [
        _MC + "test_the_renewal_photo_presign_is_staging_only_for_a_plan_that_asks_and_a_bad_type_is_refused"]}},
    ("membership-invitation-claim", "POST"): {"states": {"closed_or_archived": [_CLAIM]}},
    ("membership-invitation-claim-legacy", "POST"): {"states": {"live": [_LEGACY], "closed_or_archived": [_LEGACY]}, "tenancy": [_LEGACY]},
    ("membership-request-resubmit", "PATCH"): {"states": {"closed_or_archived": [_RESUBMIT]}, "tenancy": [_RESUBMIT]},
    ("website-origins", "PUT"): {"states": {"closed_or_archived": [
        _MC + "test_website_origins_are_replaced_audited_and_an_archived_space_refuses_its_own_manager"]}},
})


def apply(matrix):
    merge(matrix, SPEC)
