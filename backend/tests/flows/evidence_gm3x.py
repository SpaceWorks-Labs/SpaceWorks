"""GAP-MEMBER3B evidence (decisions 1150, 1169): the pinned real-object sweeps plus this lane's lifecycle tests.

``apply(matrix)`` is called at the end of ``admin_api_gmem3.apply`` and ``makerspaces_gmem3.apply``; ``merge`` skips the keys
a matrix file does not own, so one module serves every file. Sweep evidence is cited per key only where the pinned
observation proves the rule: the anonymous 401, a plain-member refusal of a REAL row, foreign == unknown, and an archived
space refusing its own manager (never a 2xx).
"""
from __future__ import annotations

import json
from pathlib import Path

from .evidence_merge import merge

_H = Path(__file__).parent
_SWEEP = "tests/flows/test_space_route_sweep_gm3x.py::test_every_open_space_route_authorizes_before_it_validates_and_hides_a_closed_space"
_AUTH = "tests/flows/test_authority_sweep_gm3x.py::test_a_real_row_refuses_nobody_and_a_plain_member_and_hides_from_a_foreign_manager"
_T = "tests/makerspaces/"
_APPR = _T + "test_flow_term_approve_renewal_gm3x.py::"
_MOD = _T + "test_flow_module_switch_gm3x.py::"
_WV = _T + "test_flow_waiver_gm3x.py::"
_BR = "tests/notifications/test_browser_routes_cx11b_g6.py::"
_WP = _BR + "test_web_push_subscription_saves_revokes_or_counts_only_owner"
_FB = _BR + "test_firebase_route_real_proof_and_native_refusal"
_GL = _BR + "test_global_browser_metadata_has_no_tenant_switch_or_membership_gate"


def _load(name):
    try:
        return json.loads((_H / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _refused(status):
    return status in (403, 404)


def _from_pins(observed, node):
    spec = {}
    for key, row in observed.items():
        name, verb = key.split("|")
        cells = {}
        if row["anon"][0] == 401 and _refused(row["member"][0]):
            cells["roles"] = [node]
        if row["foreign"] == row["unknown"] and _refused(row["foreign"][0]):
            cells["tenancy"] = [node]
        if _refused(row["archived"][0]):
            cells["states"] = {"closed_or_archived": [node]}
        if cells:
            spec[(name, verb)] = cells
    return spec


SPEC = {
    ("admin-membership-term-approve-renewal", "POST"): {
        "states": {"live": [_APPR + "test_approval_is_200_once_and_a_second_approval_keeps_the_first_stamp_and_one_audit_row"],
                   "closed_or_archived": [_APPR + "test_a_plan_that_does_not_ask_and_a_cancelled_term_are_refused_400_and_stay_unstamped"]},
        "roles": [_APPR + "test_a_plain_member_a_stranger_and_an_unknown_term_are_all_the_same_404_and_nothing_is_stamped"],
        "tenancy": [_APPR + "test_a_plain_member_a_stranger_and_an_unknown_term_are_all_the_same_404_and_nothing_is_stamped"]},
    ("admin-module-install", "POST"): {
        "states": {"live": [_MOD + "test_uninstalling_membership_keeps_a_live_term_and_its_debt_and_reinstalling_restores_the_surface"],
                   "closed_or_archived": [_MOD + "test_an_unknown_key_and_a_missing_key_are_refused_400_and_change_nothing"]},
        "roles": [_MOD + "test_a_member_a_foreign_manager_and_an_unknown_space_never_reach_the_body_and_change_nothing"],
        "tenancy": [_MOD + "test_a_member_a_foreign_manager_and_an_unknown_space_never_reach_the_body_and_change_nothing"]},
    ("admin-module-uninstall", "POST"): {
        "states": {"live": [_MOD + "test_uninstalling_membership_keeps_a_live_term_and_its_debt_and_reinstalling_restores_the_surface"],
                   "closed_or_archived": [_MOD + "test_an_unknown_key_and_a_missing_key_are_refused_400_and_change_nothing"]},
        "roles": [_MOD + "test_a_member_a_foreign_manager_and_an_unknown_space_never_reach_the_body_and_change_nothing"],
        "tenancy": [_MOD + "test_a_member_a_foreign_manager_and_an_unknown_space_never_reach_the_body_and_change_nothing"]},
    ("admin-makerspace-waiver", "PUT"): {
        "states": {"live": [_WV + "test_publishing_supersedes_the_active_version_refuses_a_repeated_version_and_clearing_is_idempotent"],
                   "closed_or_archived": [_WV + "test_a_publish_without_body_or_version_is_400_and_changes_nothing"]}},
    ("admin-membership-waiver-witness", "POST"): {
        "states": {"live": [_WV + "test_witnessing_stamps_the_current_version_and_the_actor_each_time_and_needs_an_active_waiver"],
                   "closed_or_archived": [_WV + "test_a_revoked_membership_cannot_be_witnessed_and_stays_unstamped"]},
        "roles": [_WV + "test_a_plain_member_and_a_foreign_manager_are_refused_before_the_body_and_anonymous_is_401"],
        "tenancy": [_WV + "test_a_plain_member_and_a_foreign_manager_are_refused_before_the_body_and_anonymous_is_401"]},
}

for _key, _node in ((("browser-alert-subscriptions", "POST"), _WP), (("browser-alert-subscriptions", "DELETE"), _WP),
                    (("browser-firebase-challenge", "POST"), _FB), (("browser-firebase-challenge", "DELETE"), _FB),
                    (("browser-firebase-confirm", "POST"), _FB), (("browser-firebase-may-resume", "POST"), _FB),
                    (("browser-firebase-global-may-resume", "POST"), _GL)):
    SPEC[_key] = {"states": {"live": [_node], "closed_or_archived": [_node]}}
SPEC[("browser-firebase-global-may-resume", "POST")]["tenancy"] = [_GL]

_UP = _T + "test_flow_member_admission_uploads_gm3x.py::"
_AF989 = _T + "test_application_files_989.py::"
_FOREIGN_REQ = _UP + "test_a_foreign_request_id_answers_exactly_like_a_missing_one_on_presign_and_complete"
_MODULE_OFF = _UP + "test_with_the_membership_module_off_every_upload_route_is_the_module_404_and_creates_nothing"
SPEC.update({
    ("member-admission-file-presign", "POST"): {
        "states": {"closed_or_archived": [_AF989 + "test_presign_for_a_request_waits_for_an_editable_state_and_is_the_owners", _MODULE_OFF]},
        "tenancy": [_FOREIGN_REQ]},
    ("member-admission-file-complete", "POST"): {
        "states": {"closed_or_archived": [_UP + "test_a_closed_request_refuses_complete_with_the_exact_code_and_a_foreign_upload_key_is_not_found", _MODULE_OFF]},
        "tenancy": [_FOREIGN_REQ]},
    ("member-admission-photo", "POST"): {
        "states": {"live": [_T + "test_admission_commands_cx11a_a4.py::test_join_photo_presign_is_staging_only_and_photo_policy_off_refuses_without_write"],
                   "closed_or_archived": [_MODULE_OFF]},
        "na": {"tenancy": "Applicant route: the only id is the space and an applicant needs no membership of it (486/494); no tenant row is addressed."}},
    ("member-admission-file", "DELETE"): {
        "states": {"closed_or_archived": [_UP + "test_complete_is_idempotent_and_discard_is_204_once_then_404_and_a_stranger_cannot_discard"]}},
})

_OI = "tests/organizations/test_flow_org_invitations_gm3x.py::"
_OI_FOREIGN = _OI + "test_a_stranger_gets_exactly_what_an_unknown_organization_gets_on_create_and_revoke"
SPEC.update({
    ("admin-organization-invitations", "POST"): {"tenancy": [_OI_FOREIGN]},
    ("admin-organization-invitation-revoke", "DELETE"): {
        "roles": [_OI + "test_revoking_is_204_once_idempotent_after_a_plain_member_is_refused_403_and_refuses_a_redeemed_invitation_409"],
        "tenancy": [_OI_FOREIGN]},
    ("auth-organization-invitation-redeem", "POST"): {
        "tenancy": [_OI + "test_redeeming_is_single_use_a_revoked_one_is_409_and_an_unknown_token_is_the_exact_404"]},
})

_O = "tests/organizations/"
SPEC.update({
    ("admin-organization-links", "POST"): {
        "states": {"closed_or_archived": [_O + "test_admin_create_link.py::test_inactive_organization_cannot_extend_reach_or_write_a_link_audit"]},
        "roles": [_O + "test_admin_create_link.py::test_create_is_superadmin_only_and_audited"]},
    ("admin-organization-list", "POST"): {
        "na": {"closed_or_archived": "Creates a new organization; no existing object whose closed or archived state could matter.",
               "tenancy": "Creates a new organization; no existing tenant row is addressed."}},
    ("admin-organization-resubmit", "POST"): {
        "states": {"closed_or_archived": [_O + "test_review_census_cx9_wp4r3b.py::test_resubmit_from_every_standing_preserves_history_on_forbidden_transition"]}},
    ("auth-organizations-self-service", "POST"): {
        "states": {"closed_or_archived": [_O + "test_self_creation.py::test_self_creation_is_off_by_default_and_does_not_write"]}},
})

_SA = _T + "test_flow_settings_authority_gm3x.py::"
_SA_AUTH = _SA + "test_a_module_manager_a_stranger_and_anonymous_are_refused_before_the_body_and_nothing_is_written"
SPEC.update({
    ("admin-settings-authority-grants", "PUT"): {
        "states": {"live": [_SA + "test_grants_are_created_revoked_and_repeated_with_one_audit_row_per_change"],
                   "closed_or_archived": [_SA + "test_a_grant_to_an_ineligible_person_an_unknown_module_or_a_bad_body_is_400_and_changes_nothing"]},
        "roles": [_SA_AUTH], "tenancy": [_SA_AUTH]},
    ("admin-settings-authority-locks", "PUT"): {
        "states": {"live": [_SA + "test_locks_are_created_once_released_once_and_a_security_key_is_refused_400"],
                   "closed_or_archived": [_SA + "test_locks_are_created_once_released_once_and_a_security_key_is_refused_400"]},
        "roles": [_SA_AUTH], "tenancy": [_SA_AUTH]},
})

_SC = "tests/space_controls/test_flow_space_control_actions_gm3x.py::"
_SC_ROLES = _SC + "test_a_staff_manager_is_403_and_an_anonymous_visitor_is_sent_to_login_and_nothing_changes"
_SC_NA = "The operator picks rows in the platform-wide changelist and holds platform authority; no tenant boundary is crossed."
for _action, _test in (("suspend_makerspaces", "test_suspend_needs_a_reason_pauses_an_active_space_once_and_refuses_a_paused_one"),
                       ("unsuspend_makerspaces", "test_unsuspend_restores_a_paused_space_once_and_refuses_an_active_one"),
                       ("read_only_makerspaces", "test_read_only_is_set_once_lifted_once_and_each_wrong_state_shows_its_exact_message"),
                       ("lift_read_only_makerspaces", "test_read_only_is_set_once_lifted_once_and_each_wrong_state_shows_its_exact_message"),
                       ("cancel_makerspace_schedules", "test_cancelling_a_schedule_clears_it_once_and_a_space_without_one_is_refused_with_the_exact_message")):
    SPEC[("control-action", f"makerspaces.makerspace.{_action}")] = {
        "states": {"allowed_rows": [_SC + _test], "refused_rows": [_SC + _test]}, "roles": [_SC_ROLES], "na": {"tenancy": _SC_NA}}

_LA = "tests/space_controls/test_flow_lifecycle_actions_gm3x.py::"
_GL = "tests/governance/test_gov_lifecycle_admin.py::"
_GL_ROLES = _GL + "test_lifecycle_selection_and_direct_confirmation_need_recent_proof"
_GL_ALLOWED = _GL + "test_recent_platform_operator_can_archive_unarchive_and_purge_hidden_row"
for _action, _refused_test in (("archive_makerspaces", "test_archiving_an_already_archived_space_is_refused_and_writes_no_second_audit_row"),
                          ("unarchive_makerspaces", "test_unarchiving_an_active_space_is_refused_with_the_exact_message_and_writes_nothing"),
                          ("purge_makerspaces", "test_purging_an_active_space_is_refused_with_the_exact_message_and_the_row_stays")):
    SPEC[("control-action", f"makerspaces.makerspace.{_action}")] = {
        "states": {"allowed_rows": [_GL_ALLOWED], "refused_rows": [_LA + _refused_test]}, "roles": [_GL_ROLES],
        "na": {"tenancy": _SC_NA}}

_PS = "tests/l26_local/test_public_stats_settings.py::"
_CN = "tests/admin_api/test_configuration_routes_cx11b_g4.py::test_closed_notice_route_effect_and_restoration"
SPEC.update({
    ("admin-makerspace-public-stats-settings", "PUT"): {
        "states": {"live": [_PS + "test_space_manager_saves_every_key_audited_as_settings_changed"],
                   "closed_or_archived": [_PS + "test_invalid_values_are_refused", _PS + "test_member_and_anonymous_are_refused"]}},
    ("admin-makerspace-public-stats-settings", "PATCH"): {
        "states": {"live": [_PS + "test_own_area_visibility_uses_existing_grant_and_audits_each_key"],
                   "closed_or_archived": [_PS + "test_partial_unknown_or_empty_inputs_are_typed_validation_errors"]}},
    ("admin-makerspace-public-closed-notice", "PUT"): {"states": {"live": [_CN], "closed_or_archived": [_CN]}},
})

_NI = "tests/comp4/test_notice_image.py::"
_SD = "tests/showcase/test_directory.py::"
SPEC.update({
    ("admin-space-notice-image", "POST"): {
        "states": {"live": [_NI + "test_upload_normalises_to_webp_charges_storage_and_audits"],
                   "closed_or_archived": [_NI + "test_switch_off_hides_every_picture_route"]},
        "roles": [_NI + "test_refusals_bad_image_missing_alt_no_action_and_unknown_notice"]},
    ("admin-space-notice-image", "DELETE"): {
        "states": {"live": [_NI + "test_detach_audits_and_the_page_builder_frees_the_bytes_once"],
                   "closed_or_archived": [_NI + "test_switch_off_hides_every_picture_route"]},
        "roles": [_NI + "test_refusals_bad_image_missing_alt_no_action_and_unknown_notice"]},
    ("admin-showcase-hide", "DELETE"): {
        "states": {"live": [_SD + "test_staff_can_hide_and_restore_a_skill_audited"],
                   "closed_or_archived": [_SD + "test_hide_is_idempotent", _SD + "test_hide_refusals"]}},
    ("admin-showcase-hides", "POST"): {
        "states": {"closed_or_archived": [_SD + "test_hide_is_idempotent", _SD + "test_hide_refusals"]}},
})

_PI = "tests/test_public_images.py::"
_PA = _T + "test_profile_api.py::"
for _n in ("logo", "cover"):
    for _v in ("POST", "PUT"):
        SPEC[(f"admin-makerspace-{_n}", _v)] = {"states": {"live": [_PI + "test_makerspace_logo_and_cover_upload_attach"]}}
    SPEC[(f"admin-makerspace-{_n}", "DELETE")] = {"states": {"live": [_PI + "test_makerspace_logo_delete_clears_key"]}}
SPEC[("admin-makerspace-profile", "PATCH")] = {
    "states": {"live": [_PA + "test_profile_patch_uses_existing_currency_authority_and_audits_only_fields"],
               "closed_or_archived": [_PA + "test_archived_makerspaces_are_not_profile_targets"]},
    "roles": [_PA + "test_inventory_manager_has_no_profile_action"],
    "tenancy": [_PA + "test_cross_tenant_manager_cannot_read_or_write_profile"]}

_PM = "tests/showcase/test_flow_member_project_media_gm3x.py::"
_TP = "tests/showcase/test_projects.py::"
_SJ = "tests/review_join/test_secfix_join.py::"
_M_CLOSED = _PM + "test_media_routes_of_a_deleted_project_are_the_exact_404_and_attach_nothing"
_M_FOREIGN = _PM + "test_someone_elses_project_answers_exactly_like_a_missing_one_on_every_media_route"
_M_ANON = _PM + "test_anonymous_gets_401_on_every_media_and_notice_route"
_M_INVITE = _PM + "test_an_invitation_or_block_that_is_not_the_callers_is_the_exact_missing_404_and_unchanged"
_LIVE_MEDIA = _TP + "test_banner_and_gallery_upload_and_clear"
SPEC.update({
    ("member-project-banner", "PUT"): {"states": {"live": [_LIVE_MEDIA], "closed_or_archived": [_M_CLOSED]}, "tenancy": [_M_FOREIGN]},
    ("member-project-banner", "DELETE"): {"states": {"live": [_LIVE_MEDIA], "closed_or_archived": [_M_CLOSED]}, "tenancy": [_M_FOREIGN]},
    ("member-project-gallery", "POST"): {"states": {"live": [_LIVE_MEDIA], "closed_or_archived": [_M_CLOSED]}, "tenancy": [_M_FOREIGN]},
    ("member-project-gallery-image", "DELETE"): {"states": {"live": [_LIVE_MEDIA], "closed_or_archived": [_M_CLOSED]}, "tenancy": [_M_FOREIGN]},
    ("member-project-invite", "POST"): {
        "states": {"live": [_SJ + "test_a_minor_is_invited_not_added_and_acceptance_needs_guardian_consent"], "closed_or_archived": [_M_INVITE]},
        "tenancy": [_M_INVITE]},
    ("member-project-invite", "DELETE"): {
        "states": {"live": [_SJ + "test_declining_an_invite_blocks_that_owner"], "closed_or_archived": [_M_INVITE]}, "tenancy": [_M_INVITE]},
    ("member-project-block", "DELETE"): {
        "states": {"closed_or_archived": [_M_INVITE]}, "tenancy": [_M_INVITE]},
    ("member-project-notices", "POST"): {
        "states": {"closed_or_archived": [_M_ANON]},
        "na": {"tenancy": "Marks the caller's own notices as seen; it addresses no id, so there is no foreign row to hide."}},
})

_AK = "tests/parity_0120/profile_fix/test_account_image_keys.py::"
_OWN = "The caller's own account profile; no id is addressed, so there is no foreign row to hide."
for _v in ("POST", "PUT", "DELETE"):
    SPEC[("member-global-profile-image", _v)] = {
        "states": {"live": [_AK + "test_membership_less_account_gets_an_account_key_and_can_attach_it"],
                   "closed_or_archived": [_AK + "test_account_key_is_deleted_on_account_profile_purge"]},
        "tenancy": [_AK + "test_account_key_is_not_attachable_by_another_account"]}
for _k in (("member-global-profile", "PATCH"), ("member-global-profile", "PUT"), ("member-global-profile-project-import", "POST")):
    SPEC[_k] = {"na": {"tenancy": _OWN}}

_PB = "tests/public_pages/test_flow_page_builder_http_gm3x.py::"
_PB_LIFE = _PB + "test_the_page_builder_lifecycle_is_exact_and_a_stale_version_is_the_409_that_changes_nothing"
for _n, _v in (("editor", "PUT"), ("handle", "PUT"), ("handle", "DELETE"), ("preview", "POST"), ("publish", "POST"), ("unpublish", "POST")):
    SPEC[(f"makerspace-public-page-{_n}", _v)] = {"states": {"live": [_PB_LIFE]}}

_HOST = {"roles": "Host-side operator command (shell access is the gate); there is no HTTP role.",
         "tenancy": "Host-side operator command; it is not addressed by a tenant id."}
_SA_DEF = _T + "test_setup_areas.py::test_defaults_apply_audited_and_idempotently"
_PF = "tests/fixed_roles/test_preview_command.py::test_json_contains_structured_per_membership_scope_evidence"
SPEC.update({
    ("command", "apply_setup_areas"): {"states": {"run": [_SA_DEF], "rerun_idempotent": [_SA_DEF]}, "na": _HOST},
    ("command", "preview_fixed_roles"): {"states": {"run": [_PF], "rerun_idempotent": [_PF]}, "na": {"tenancy": _HOST["tenancy"]}},
    ("command", "recompute_storage"): {
        "states": {"rerun_idempotent": ["tests/evidence/test_storage_recompute_cx7_p5.py::test_recompute_keeps_unconverted_evidence_in_the_reservation_only"]},
        "na": {"roles": _HOST["roles"]}},
})

_RR = _T + "test_flow_member_renewal_reconfirm_gm3x.py::"
SPEC.update({
    ("member-account-renewal", "POST"): {"states": {"live": [_RR + "test_the_member_reconfirms_once_the_second_confirmation_is_the_exact_400_and_only_keys_are_audited"]}},
})


def apply(matrix):
    merge(matrix, SPEC)
    merge(matrix, _from_pins(_load("gm3x_space_pins.json").get("observed", {}), _SWEEP))
    merge(matrix, _from_pins(_load("gm3x_authority_pins.json"), _AUTH))
    apply_members(matrix)
    apply_orgs(matrix)
    from .evidence_gm3y import apply as apply_gm3y  # GAP-MEMBER3C; this file is at the 300-line ceiling
    apply_gm3y(matrix)


def apply_members(matrix):
    observed = _load("gm3x_member_pins.json").get("observed", {})
    node = ("tests/flows/test_space_route_sweep_gm3x.py::"
            "test_a_member_of_an_archived_space_gets_exactly_what_an_unknown_space_gets_on_every_open_member_route")
    merge(matrix, {tuple(k.split("|")): {"states": {"closed_or_archived": [node]}}
                   for k, row in observed.items() if row["archived"] == row["unknown"] and _refused(row["archived"][0])})


def apply_orgs(matrix):
    observed = _load("gm3x_org_pins.json").get("observed", {})
    node = ("tests/flows/test_space_route_sweep_gm3x.py::"
            "test_every_open_organization_page_route_authorizes_before_it_validates_and_hides_a_closed_organization")
    spec = {}
    for k, row in observed.items():
        cells = {}
        if row["anon"][0] == 401 and _refused(row["member"][0]):
            cells["roles"] = [node]
        if row["foreign"] == row["unknown"] and _refused(row["foreign"][0]):
            cells["tenancy"] = [node]
        if _refused(row["inactive"][0]):
            cells["states"] = {"closed_or_archived": [node]}
        if cells:
            spec[tuple(k.split("|"))] = cells
    merge(matrix, spec)
