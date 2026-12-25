"""GAP-MEMBER3 promotion of the seeded `makerspaces`, `notifications` and `organizations` routes (decision 1150).

Each ``matrix_makerspaces*.py`` / ``matrix_notifications.py`` / ``matrix_organizations.py`` calls ``apply(EDIT_FLOW_MATRIX)``
at its end; the evidence is MERGED into the keys that file owns (``evidence_merge.merge``). Every node id is an existing
test. Member self-service routes address the caller's own rows, so their roles cell is the sweep's anonymous challenge and
their tenancy cell is a foreign-owner == missing proof from this lane's tests.
"""
from __future__ import annotations

from .evidence_merge import ANON, FOREIGN, member_refusal, merge
from .gmem3_sweep_keys import MEMBER, STAFF_SPACE

_T = "tests/makerspaces/"
_PR = _T + "test_flow_member_profile_gmem3.py::"
_CM = _T + "test_flow_member_commands_gmem3.py::"
_DP = _T + "test_flow_member_day_pass_gmem3.py::"
_MI = _T + "test_flow_member_minors_http_gmem3.py::"
_MOD = _T + "test_module_install.py::"
_N = "tests/notifications/"
_OG = "tests/organizations/test_flow_member_org_routes_gmem3.py::"
_PJ = "tests/showcase/test_flow_member_projects_gmem3.py::"
_AF = _T + "test_flow_member_admission_form_gmem3.py::"
_ER = _T + "test_flow_member_erasure_gmem3.py::"
_GD_LIFE = _MI + "test_the_named_guardian_signs_once_per_operation_and_revokes_then_a_second_revoke_has_nothing_left"
_GD_CLOSED = _MI + "test_a_stranger_a_cleared_minor_and_a_missing_minor_all_answer_the_same_404_on_sign_and_revoke"
_GD_GATES = _MI + "test_signing_needs_published_terms_the_explicit_acceptance_and_the_switch"
_G6 = _N + "test_staff_routes_cx11b_g6.py::"
_AC = _T + "test_flow_member_account_gmem3.py::"
_AC_CANCEL = _AC + "test_cancelling_the_renewal_is_200_once_and_a_second_cancel_keeps_the_first_stamp_and_one_audit_row"
_AC_LEAVE = _AC + "test_leaving_is_200_once_and_a_second_leave_is_refused_without_a_second_revocation"
_AC_OUTSIDER = _AC + "test_a_caller_with_no_membership_gets_exactly_what_an_unknown_space_gets_on_every_self_service_route"
_AC_ADMISSION = _AC + "test_an_applicant_cancels_their_own_request_once_and_nobody_else_can_cancel_it"

HOST_CMD = {"roles": "Host-side operator command (shell access is the gate); there is no HTTP role.",
            "tenancy": "Host-side operator command; it is not addressed by a tenant id."}
OWN_ROW_CREATE = "Creates a row under the caller's own profile; no foreign id is addressed."

_ACH_LIFE = _PR + "test_an_achievement_is_created_edited_deleted_and_a_second_delete_is_the_exact_404"
_ACH_FOREIGN = _PR + "test_someone_elses_achievement_answers_exactly_like_a_missing_one_and_is_untouched"
_TL_LIFE = _PR + "test_a_timeline_entry_is_created_edited_deleted_and_an_edit_after_delete_is_the_exact_404"
_HANDLE = _PR + "test_the_handle_is_claimed_released_reclaimed_and_a_taken_handle_is_refused"
_OUTSIDER = _PR + "test_a_non_member_addressing_a_space_profile_gets_exactly_what_an_unknown_space_gets"


def _profile(prefix, family):
    """The achievements / timeline / handle rows of one profile scope (``member-profile`` or ``member-global-profile``)."""
    scoped = prefix == "member-profile"
    outsider = [_OUTSIDER] if scoped else []
    out = {}
    for route, verbs, life, foreign, create in (
        ("achievements", ["POST"], _ACH_LIFE, _ACH_LIFE, True),
        ("achievement-detail", ["PATCH", "DELETE"], _ACH_LIFE, _ACH_FOREIGN, False),
        ("timeline", ["POST"], _TL_LIFE, _TL_LIFE, True),
        ("timeline-detail", ["PATCH", "DELETE"], _TL_LIFE, _TL_LIFE, False),
        ("handle", ["POST", "DELETE"], _HANDLE, _HANDLE, True),
    ):
        for verb in verbs:
            spec = {"states": {"live": [life], "closed_or_archived": [life]}, "roles": [ANON]}
            if create:
                spec["tenancy"] = outsider
                if not outsider:
                    spec["na"] = {"tenancy": OWN_ROW_CREATE}
            else:
                spec["tenancy"] = [foreign, *outsider]
            out[(f"{prefix}-{route}", verb)] = spec
    return out


def _lost_found():
    lf, lf3 = "tests/comp4/test_lost_found.py::", "tests/comp4/test_flow_member_lost_found_gmem3.py::"
    flow = lf + "test_log_edit_claim_flow_is_audited"
    forward = lf + "test_status_only_moves_forward"
    off = lf3 + "test_every_lost_found_write_is_404_while_the_switch_is_off_and_nothing_changes"
    foreign = lf3 + "test_an_item_of_another_space_answers_exactly_like_a_missing_item_on_every_item_route"
    refusals = lf + "test_refusals_403_404_and_switch_off"
    items = {"admin-lost-found": ([flow], [off], []), "admin-lost-found-item": ([flow], [forward, off], [foreign]),
             "admin-lost-found-claim": ([flow, lf + "test_hand_over_to_a_visitor_by_name_and_dispose"],
                                        [forward, lf + "test_only_active_members_of_this_space_can_receive_an_item"], [foreign]),
             "admin-lost-found-claim-decline": ([], [off], [foreign]),
             "admin-lost-found-dispose": ([lf + "test_hand_over_to_a_visitor_by_name_and_dispose"], [forward], [foreign])}
    out = {}
    for name, (live, closed, ten) in items.items():
        spec = {"states": {"closed_or_archived": closed}, "roles": [refusals], "tenancy": ten}
        if live:
            spec["states"]["live"] = live
        spec["states"]["live"] = spec["states"].get("live", [])
        if not spec["states"]["live"]:
            del spec["states"]["live"]
        spec["tenancy"] = ten
        if not ten:
            del spec["tenancy"]
        out[(name, "POST" if name != "admin-lost-found-item" else "PATCH")] = spec
    out[("member-lost-found-claim", "POST")] = {
        "states": {"closed_or_archived": [lf + "test_a_second_member_cannot_take_over_an_open_claim_request", off]},
        "tenancy": [refusals], "roles": [ANON]}
    return out


def _cmd(run, rerun):
    return {"states": {"run": run, "rerun_idempotent": rerun}, "na": dict(HOST_CMD)}


SPEC = {
    **_profile("member-profile", "space"),
    **_profile("member-global-profile", "global"),
    ("command", "install_module"): _cmd([_MOD + "test_install_and_uninstall_commands_round_trip"],
                                        [_CM + "test_install_module_twice_changes_nothing_the_second_time"]),
    ("command", "uninstall_module"): _cmd(
        [_MOD + "test_install_and_uninstall_commands_round_trip"],
        [_CM + "test_uninstall_module_twice_leaves_it_removed_and_adds_no_second_change",
         _CM + "test_a_core_module_uninstall_is_refused_identically_on_every_run"]),
    ("command", "list_modules"): _cmd([_MOD + "test_list_modules_command_shows_every_module"],
                                      [_CM + "test_list_modules_and_suggest_tombstones_are_read_only_and_repeatable"]),
    ("command", "suggest_tombstones"): _cmd(
        [_T + "test_lean_profiles.py::test_suggest_tombstones_names_apps_no_makerspace_uses"],
        [_CM + "test_list_modules_and_suggest_tombstones_are_read_only_and_repeatable"]),
    ("command", "claim_default_handles"): _cmd(
        [_CM + "test_claim_default_handles_twice_claims_nothing_new_the_second_time"],
        [_CM + "test_claim_default_handles_twice_claims_nothing_new_the_second_time"]),
    ("command", "erase_purged_card_details"): _cmd(
        ["tests/card_designs/test_card_erasure_backfill.py::test_the_upgrade_step_erases_once_and_reports_counts_only"],
        ["tests/card_designs/test_card_erasure_backfill.py::test_the_upgrade_step_erases_once_and_reports_counts_only"]),
    ("command", "finish_card_reasons"): _cmd(
        ["tests/makerspaces/test_member_card_revoke_reason_b21.py::test_the_command_finishes_the_kept_reasons"],
        ["tests/makerspaces/test_member_card_revoke_reason_b21.py::test_the_command_finishes_the_kept_reasons"]),
    ("command", "reconcile_selfhost_domains"): _cmd(
        ["tests/test_frontend_domain.py::test_reconcile_command_promotes_selfhost_domains"],
        [_CM + "test_reconcile_selfhost_domains_twice_is_stable"]),
    ("command", "refresh_github_contributions"): {
        "states": {"rerun_idempotent": [_T + "test_membership_profile_remaining.py::test_github_command_skips_fresh_profiles_and_continues_after_unavailable_profile"]},
        "na": dict(HOST_CMD)},
    ("command", "purge_module_data"): {
        "states": {"rerun_idempotent": [_T + "test_purge_preflight_and_archive_impact.py::test_preflight_prints_and_deletes_nothing"]},
        "na": dict(HOST_CMD)},
    ("command", "setup_instance"): {
        "states": {"rerun_idempotent": ["tests/accounts/test_install_login_methods.py::test_setup_applies_only_on_first_creation",
                                        _MOD + "test_setup_instance_applies_the_requested_profile_once"]},
        "na": dict(HOST_CMD)},
    ("member-account-cancel", "POST"): {
        "states": {"live": [_AC_CANCEL], "closed_or_archived": [_AC_CANCEL]}, "roles": [ANON], "tenancy": [_AC_OUTSIDER]},
    ("member-account-leave", "POST"): {
        "states": {"live": [_AC_LEAVE], "closed_or_archived": [_AC_LEAVE]}, "roles": [ANON], "tenancy": [_AC_OUTSIDER]},
    ("member-account-renewal", "POST"): {"roles": [ANON], "tenancy": [_AC_OUTSIDER]},
    ("member-account-renewal-photo", "POST"): {"roles": [ANON], "tenancy": [_AC_OUTSIDER]},
    ("member-admission-cancel", "POST"): {
        "states": {"live": [_AC_ADMISSION], "closed_or_archived": [_AC_ADMISSION]}, "roles": [ANON], "tenancy": [_AC_ADMISSION]},
    ("member-guardian-consent-sign", "POST"): {
        "states": {"live": [_GD_LIFE], "closed_or_archived": [_GD_CLOSED, _GD_GATES]}, "roles": [ANON], "tenancy": [_GD_CLOSED]},
    ("member-guardian-consent-revoke", "POST"): {
        "states": {"live": [_GD_LIFE], "closed_or_archived": [_GD_LIFE, _GD_CLOSED]}, "roles": [ANON], "tenancy": [_GD_CLOSED]},
    ("member-erasure-requests", "POST"): {
        "states": {"closed_or_archived": [_ER + "test_an_erasure_request_is_201_one_open_at_a_time_and_a_decided_one_frees_the_slot",
                                          _ER + "test_the_switch_off_refuses_a_new_request_and_a_withdraw_and_keeps_the_open_row"]},
        "roles": [ANON]},
    ("member-erasure-request-withdraw", "POST"): {
        "states": {"closed_or_archived": [_ER + "test_withdrawing_is_200_once_and_a_second_withdraw_is_refused_without_a_second_audit_row"]},
        "tenancy": [_ER + "test_another_members_request_answers_exactly_like_a_missing_one_and_stays_open"], "roles": [ANON]},
    ("member-admission-form", "PUT"): {
        "states": {"live": [_AF + "test_the_form_is_refused_before_acceptance_taken_once_and_refused_again_once_completed"],
                   "closed_or_archived": [_AF + "test_the_form_is_refused_before_acceptance_taken_once_and_refused_again_once_completed",
                                          _AF + "test_an_overdue_form_is_refused_and_a_stranger_has_no_form_to_complete"]},
        "roles": [ANON]},
    ("member-project", "PATCH"): {
        "states": {"live": [_PJ + "test_the_owner_edits_a_live_project_and_an_invalid_edit_changes_nothing"],
                   "closed_or_archived": [_PJ + "test_a_deleted_project_answers_the_exact_404_to_every_further_edit_and_the_team_routes"]},
        "roles": [ANON], "tenancy": [_PJ + "test_someone_elses_project_answers_exactly_like_a_missing_one_and_is_untouched"]},
    ("member-project", "DELETE"): {
        "states": {"live": ["tests/showcase/test_projects.py::test_delete_removes_project_from_every_profile"],
                   "closed_or_archived": [_PJ + "test_a_deleted_project_answers_the_exact_404_to_every_further_edit_and_the_team_routes"]},
        "roles": [ANON], "tenancy": [_PJ + "test_someone_elses_project_answers_exactly_like_a_missing_one_and_is_untouched"]},
    ("member-project-teammates", "POST"): {
        "states": {"live": ["tests/showcase/test_projects.py::test_teammate_sees_project_on_their_profile_and_public_card"],
                   "closed_or_archived": [_PJ + "test_a_deleted_project_answers_the_exact_404_to_every_further_edit_and_the_team_routes"]},
        "roles": [ANON], "tenancy": [_PJ + "test_someone_elses_project_answers_exactly_like_a_missing_one_and_is_untouched"]},
    ("member-project-teammate", "DELETE"): {
        "states": {"live": ["tests/showcase/test_projects.py::test_teammate_can_leave_and_owner_can_remove"],
                   "closed_or_archived": [_PJ + "test_a_deleted_project_answers_the_exact_404_to_every_further_edit_and_the_team_routes"]},
        "roles": [ANON], "tenancy": [_PJ + "test_someone_elses_project_answers_exactly_like_a_missing_one_and_is_untouched"]},
    **_lost_found(),
    ("admin-organization-detail", "PATCH"): {
        "states": {"closed_or_archived": [_OG + "test_deleting_is_204_once_a_plain_member_is_refused_and_every_edit_after_it_is_the_exact_404"]},
        "roles": [_OG + "test_the_governor_edits_a_live_organization_and_a_plain_member_is_refused_403_unchanged"],
        "tenancy": [_OG + "test_a_stranger_gets_exactly_what_an_unknown_organization_gets_on_edit_and_delete"]},
    ("admin-organization-detail", "DELETE"): {
        "states": {"closed_or_archived": [_OG + "test_deleting_is_204_once_a_plain_member_is_refused_and_every_edit_after_it_is_the_exact_404"]},
        "roles": [_OG + "test_deleting_is_204_once_a_plain_member_is_refused_and_every_edit_after_it_is_the_exact_404"]},
    ("admin-organization-resubmit", "POST"): {
        "tenancy": [_OG + "test_resubmit_and_review_answer_a_stranger_exactly_like_an_unknown_organization"]},
    ("admin-organization-review", "POST"): {
        "tenancy": [_OG + "test_resubmit_and_review_answer_a_stranger_exactly_like_an_unknown_organization"]},
    ("notifications-read", "POST"): {"states": {"live": [_G6 + "test_legacy_feed_exact_row_and_read_audit_restore"],
                                               "closed_or_archived": [_G6 + "test_legacy_feed_exact_row_and_read_audit_restore"]},
                                     "roles": [ANON], "tenancy": [_G6 + "test_legacy_feed_exact_row_and_read_audit_restore"]},
    ("notifications-read-all", "POST"): {"states": {"live": [_G6 + "test_legacy_feed_exact_row_and_read_audit_restore"],
                                                    "closed_or_archived": [_G6 + "test_legacy_feed_exact_row_and_read_audit_restore"]},
                                         "roles": [ANON], "tenancy": [_G6 + "test_legacy_feed_exact_row_and_read_audit_restore"]},
    ("broadcast-create", "POST"): {"states": {"live": [_G6 + "test_broadcast_routes_keep_exact_source_recipient_and_announcement"],
                                              "closed_or_archived": [_G6 + "test_broadcast_routes_keep_exact_source_recipient_and_announcement"]},
                                   "roles": [ANON], "tenancy": [_G6 + "test_broadcast_routes_keep_exact_source_recipient_and_announcement"]},
    ("inbox-read-all", "POST"): {
        "states": {"live": [_N + "test_inbox_conditions_246.py::test_read_all_marks_only_my_rows_in_this_space_and_is_repeatable"],
                   "closed_or_archived": [_N + "test_inbox_routes_cx11b_g6.py::test_personal_route_effect_and_standing_survive_each_independent_switch"]},
        "roles": [ANON], "tenancy": [_N + "test_inbox_conditions_246.py::test_read_all_marks_only_my_rows_in_this_space_and_is_repeatable"]},
    ("member-day-pass-purchase", "POST"): {
        "states": {"closed_or_archived": [_DP + "test_the_member_cannot_buy_an_archived_product_and_no_pass_is_issued"]},
        "roles": [ANON]},
}


_TENANCY_SWEEP = "tests/flows/test_tenancy_sweep_gmem3.py::test_a_member_of_another_space_gets_exactly_what_an_unknown_space_gets"
_VALIDATES_FIRST = {("member-admission-file-complete", "POST"), ("member-admission-file-presign", "POST"),
                    ("member-admission-photo", "POST")}  # strict xfail in the sweep: authorize-first defect (1169), stays open


def _tenancy_keys():
    import json
    from pathlib import Path
    raw = json.loads((Path(__file__).parent / "gmem3_tenancy_keys.json").read_text(encoding="utf-8"))
    return [tuple(k) for k in raw if tuple(k) not in _VALIDATES_FIRST]


def sweep(matrix):
    """The sweep's proofs: foreign space == unknown space on staff routes, plus the plain-member refusal where pinned."""
    merge(matrix, {key: {"roles": ([ANON, *member_refusal(key)] if member_refusal(key) else []), "tenancy": [FOREIGN]}
                   for key in STAFF_SPACE})
    merge(matrix, {key: {"roles": [ANON]} for key in MEMBER})
    merge(matrix, {key: {"tenancy": [_TENANCY_SWEEP]} for key in _tenancy_keys()})


def apply(matrix):
    from .evidence_gm3x import apply as gm3x

    merge(matrix, SPEC)
    sweep(matrix)
    gm3x(matrix)
