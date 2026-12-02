"""EVT-GAP-D promotion of the `states` cells of the events routes in matrix_events_5/6/7 (decisions 1150, 1169, 1172).

Each `matrix_events_5/6/7.py` calls ``apply(EDIT_FLOW_MATRIX)`` at its end. Only the `states` of the keys below are
replaced (a reviewed live node and a reviewed closed node each); roles, tenancy and na are never touched. Live proofs are the
cx11a_a2/a3/a4 route tests (exact owner effect, audit row, receipt, switch-off). Closed proofs are the EVT-GAP-D tests that
run the same bodies on a cancelled / completed event, or pin the exact typed refusal. Every node id is an existing test.
Not named ``matrix_*`` so the guard does not load it as a registry.
"""
from __future__ import annotations

_A = "tests/events/"
_APP = _A + "test_application_member_routes_cx11a_a3.py::test_member_application_retains_exact_owner_effect_and_refuses_switch_off"
_ROLEAPP = _A + "test_contribution_member_routes_cx11a_a3.py::test_role_owner_effect_is_retained_and_each_switch_hides_only_its_surface"
_SHIFT = _A + "test_shift_member_routes_cx11a_a3.py::test_shift_surface_keeps_signup_attendance_hours_and_refuses_disabled_effect"
_TEAM = _A + "test_team_routes_cx11a_a3.py::test_team_command_retains_effect_and_replay_is_refused_before_receipts_off"
_MENT = _A + "test_mentoring_routes_cx11a_a2.py::test_member_help_and_office_hours_keep_owned_rows_across_each_switch"
_GAL = _A + "test_gallery_routes_cx11a_a2.py::test_gallery_member_consent_keeps_owned_generation_and_revision"
_PRIZE = _A + "test_prize_member_routes_cx11a_a2.py::test_winner_commands_keep_owned_share_claim_and_safe_audit"
_RES = _A + "test_sponsor_routes_cx11a_a2.py::test_resume_owner_commands_retain_asset_bound_consent_and_append_only_history"
_PCV = _A + "test_peoples_choice_routes_cx11a_a2.py::test_choice_member_and_public_consumers_allow_no_host_standing_and_hide_off"
_UPL = _A + "test_asset_commands_cx11a_a4.py::test_upload_create_detail_complete_abort_and_resume_delete_keep_work_and_receipts"
_MULTI = _A + "test_asset_commands_cx11a_a4.py::test_multipart_parts_and_resume_refresh_real_staging_grant_and_keep_upload"
_SUB = _A + "test_submission_commands_cx11a_a4.py::test_project_save_submit_amend_triage_withdraw_retains_snapshots_and_receipts"
_FEE = _A + "test_submission_money_saved_cx11a_a4.py::test_entry_fee_records_exact_unclaimed_debt_and_charge_projection_tracks_switches"
_SAVED = _A + "test_submission_money_saved_cx11a_a4.py::test_from_saved_creates_independent_participant_copy_and_receipt_is_refused_off"
_ATT = _A + "test_attendance_lists_cx11a_a4.py::test_member_attendance_own_reply_is_retained_and_hidden_from_peer"
_CM = _A + "test_closed_event_member_programme_evtgd.py::"
_CR = _A + "test_closed_event_refusals_evtgd.py::"
_C_APP = _CM + "test_application_commands_apply_on_a_closed_event"
_C_APP_REF = _CR + "test_application_save_submit_and_rsvp_are_refused_on_a_closed_event"
_C_ROLE = _CM + "test_role_application_commands_apply_on_a_closed_event"
_C_ROLE_REF = _CR + "test_role_application_open_commands_are_refused_on_a_closed_event"
_C_SHIFT = _CM + "test_shift_commands_apply_on_a_closed_event"
_C_SHIFT_REF = _CR + "test_shift_apply_is_refused_on_a_closed_event"
_C_TEAM = _CM + "test_team_commands_apply_on_a_closed_event"
_C_HELP = _CM + "test_help_and_office_hours_commands_apply_on_a_closed_event"
_C_GAL = _CM + "test_gallery_consent_commands_apply_on_a_closed_event"
_C_RES = _CM + "test_resume_consent_commands_apply_on_a_closed_event"
_C_VOTE = _CM + "test_peoples_choice_vote_applies_on_a_closed_event"
_C_UPL = _CM + "test_upload_commands_apply_on_a_closed_event"
_C_MULTI = _CM + "test_multipart_parts_and_resume_apply_on_a_closed_event"
_C_SUB = _CM + "test_project_save_submit_withdraw_apply_on_a_closed_event"
_C_FEE = _CM + "test_entry_fee_debt_is_recorded_on_a_closed_event"
_C_SAVED = _CM + "test_from_saved_resume_copy_applies_on_a_closed_event"
_C_PRIZE = _CM + "test_winner_commands_apply_on_a_closed_event"


def _s(live, closed):
    return {"live": list(live), "closed_or_archived": list(closed)}


_P = "events-programme-member-"
STATES = {
    (_P + "application-date-review", "POST"): _s([_APP], [_C_APP]),
    (_P + "application-detail", "PATCH"): _s([_APP], [_C_APP_REF]),
    (_P + "application-rsvp", "POST"): _s([_APP], [_C_APP_REF]),
    (_P + "application-submit", "POST"): _s([_APP], [_C_APP_REF]),
    (_P + "application-withdraw", "POST"): _s([_APP], [_C_APP]),
    (_P + "attendance", "POST"): _s([_ATT], [_CR + "test_member_attendance_reply_is_refused_once_the_event_has_ended"]),
    (_P + "gallery-consent-grant", "POST"): _s([_GAL], [_C_GAL]),
    (_P + "gallery-consent-withdraw", "POST"): _s([_GAL], [_C_GAL]),
    (_P + "help-cancel", "POST"): _s([_MENT], [_C_HELP]),
    (_P + "help-collection", "POST"): _s([_MENT], [_C_HELP]),
    (_P + "help-comments", "POST"): _s([_MENT], [_C_HELP]),
    (_P + "help-reopen", "POST"): _s([_MENT], [_C_HELP]),
    (_P + "office-hours-booking-cancel", "POST"): _s([_MENT], [_C_HELP]),
    (_P + "office-hours-booking-create", "POST"): _s([_MENT], [_C_HELP]),
    (_P + "participant-resume-abort", "POST"): _s([_UPL], [_C_UPL]),
    (_P + "participant-resume-complete", "POST"): _s([_UPL], [_C_UPL]),
    (_P + "participant-resume-detail", "DELETE"): _s([_UPL], [_C_UPL]),
    (_P + "participant-resume-from-saved", "POST"): _s([_SAVED], [_C_SAVED]),
    (_P + "participant-resumes", "POST"): _s([_UPL], [_C_UPL]),
    (_P + "peoples-choice-vote", "POST"): _s([_PCV], [_C_VOTE]),
    (_P + "prize-claim", "POST"): _s([_PRIZE], [_C_PRIZE]),
    (_P + "prize-claim-remove", "POST"): _s([_PRIZE], [_C_PRIZE]),
    (_P + "prize-share-confirm", "POST"): _s([_PRIZE], [_C_PRIZE]),
    (_P + "prize-share-decline", "POST"): _s([_PRIZE], [_C_PRIZE]),
    (_P + "prize-split", "POST"): _s([_PRIZE], [_C_PRIZE]),
    (_P + "resume-consent-revoke", "POST"): _s([_RES], [_C_RES]),
    (_P + "resume-consents", "POST"): _s([_RES], [_C_RES]),
    (_P + "role-application-create", "POST"): _s([_ROLEAPP], [_C_ROLE_REF]),
    (_P + "role-application-date-review", "POST"): _s([_ROLEAPP], [_C_ROLE]),
    (_P + "role-application-decline", "POST"): _s([_ROLEAPP], [_C_ROLE]),
    (_P + "role-application-detail", "PATCH"): _s([_ROLEAPP], [_C_ROLE_REF]),
    (_P + "role-application-submit", "POST"): _s([_ROLEAPP], [_C_ROLE_REF]),
    (_P + "role-application-withdraw", "POST"): _s([_ROLEAPP], [_C_ROLE]),
    (_P + "shift-apply", "POST"): _s([_SHIFT], [_C_SHIFT_REF]),
    (_P + "shift-signup-check-in", "POST"): _s([_SHIFT], [_C_SHIFT]),
    (_P + "shift-signup-check-out", "POST"): _s([_SHIFT], [_C_SHIFT]),
    (_P + "shift-signup-withdraw", "POST"): _s([_SHIFT], [_C_SHIFT]),
    (_P + "team-cancel", "POST"): _s([_TEAM], [_C_TEAM]),
    (_P + "team-comments", "POST"): _s([_TEAM], [_C_TEAM]),
    (_P + "team-decline-request", "POST"): _s([_TEAM], [_C_TEAM]),
    (_P + "team-finder-me", "PATCH"): _s([_TEAM], [_C_TEAM]),
    (_P + "team-handover", "POST"): _s([_TEAM], [_CR + "test_team_handover_applies_on_a_closed_event"]),
    (_P + "team-remove-member", "POST"): _s([_TEAM], [_C_TEAM]),
    (_P + "teams-accept", "POST"): _s([_TEAM], [_C_TEAM]),
    (_P + "teams-assets-abort", "POST"): _s([_UPL], [_C_UPL]),
    (_P + "teams-assets-complete", "POST"): _s([_UPL], [_C_UPL]),
    (_P + "teams-assets-list", "POST"): _s([_UPL], [_C_UPL]),
    (_P + "teams-assets-parts", "POST"): _s([_MULTI], [_C_MULTI]),
    (_P + "teams-assets-resume", "POST"): _s([_MULTI], [_C_MULTI]),
    (_P + "teams-detail", "PATCH"): _s([_TEAM], [_C_TEAM]),
    (_P + "teams-entry-fee", "POST"): _s([_FEE], [_C_FEE]),
    (_P + "teams-invite", "POST"): _s([_TEAM], [_C_TEAM]),
    (_P + "teams-join-request", "POST"): _s([_TEAM], [_C_TEAM]),
    (_P + "teams-leave", "POST"): _s([_TEAM], [_C_TEAM]),
    (_P + "teams-list", "POST"): _s([_TEAM], [_C_TEAM]),
    (_P + "teams-lock", "POST"): _s([_TEAM], [_C_TEAM]),
    (_P + "teams-submission", "PATCH"): _s([_SUB], [_C_SUB]),
    (_P + "teams-submission-submit", "POST"): _s([_SUB], [_C_SUB]),
    (_P + "teams-submission-withdraw", "POST"): _s([_SUB], [_C_SUB]),
}


# Foreign-actor proofs: each live route test above drives a foreign-space actor (and, where it passes `missing=`, a missing id)
# through the same body and asserts the exact refusal pair with the full domain snapshot unchanged.
_OWNER_TENANCY = {key: [states["live"][0]] for key, states in STATES.items()}
_AZ = "tests/events/test_authorize_before_validate_azevt.py::"
_ROLES_ONLY = {
    ("member-event-orders", "POST"): ["tests/events/test_member_ticketing_tenancy_evtgd.py::test_an_anonymous_caller_is_refused_on_the_order_and_ticket_member_routes"],
    ("member-ticket-change-type", "POST"): ["tests/events/test_member_ticketing_tenancy_evtgd.py::test_an_anonymous_caller_is_refused_on_the_order_and_ticket_member_routes"],
}

_TENANCY_ONLY = {
    ("member-order-attendees", "POST"): {"tenancy": ["tests/events/test_member_ticketing_tenancy_evtgd.py::test_another_persons_order_or_registration_answers_exactly_like_a_missing_one"]},
    ("member-order-chase", "POST"): {"tenancy": ["tests/events/test_member_ticketing_tenancy_evtgd.py::test_another_persons_order_or_registration_answers_exactly_like_a_missing_one"]},
    ("member-order-cancel", "POST"): {"tenancy": ["tests/events/test_member_ticketing_tenancy_evtgd.py::test_another_persons_order_or_registration_answers_exactly_like_a_missing_one"]},
    ("member-order-seat-claim", "POST"): {"tenancy": ["tests/events/test_member_ticketing_tenancy_evtgd.py::test_another_persons_order_or_registration_answers_exactly_like_a_missing_one"]},
    ("member-ticket-change-type", "POST"): {"tenancy": ["tests/events/test_member_ticketing_tenancy_evtgd.py::test_another_persons_order_or_registration_answers_exactly_like_a_missing_one"]},
    ("member-event-order-quote", "POST"): {"tenancy": ["tests/events/test_member_ticketing_tenancy_evtgd.py::test_another_spaces_event_answers_exactly_like_a_missing_event_on_quote_and_place"]},
    ("member-event-orders", "POST"): {"tenancy": ["tests/events/test_member_ticketing_tenancy_evtgd.py::test_another_spaces_event_answers_exactly_like_a_missing_event_on_quote_and_place"]},
}

_EXTRA = {
    ("events-programme-admin-tracks-list", "POST"): {
        "states": _s([_AZ + "test_own_manager_valid_body_succeeds_on_a_track_definition"],
                     ["tests/events/test_closed_event_tracks_evtgd.py::test_track_create_and_edit_apply_on_a_live_and_a_closed_event"]),
        "roles": [_AZ + "test_caller_without_standing_is_refused_before_the_body_is_read"],
        "tenancy": [_AZ + "test_foreign_manager_gets_the_same_404_for_a_real_and_a_missing_id"]},
    ("events-programme-admin-tracks-detail", "PATCH"): {
        "states": _s(["tests/events/test_closed_event_tracks_evtgd.py::test_track_create_and_edit_apply_on_a_live_and_a_closed_event"],
                     ["tests/events/test_closed_event_tracks_evtgd.py::test_track_create_and_edit_apply_on_a_live_and_a_closed_event"])},
    ("events-programme-admin-volunteer-postings-list", "POST"): {"states": _s(
        [_A + "test_contribution_staff_routes_cx11a_a3.py::test_contributor_configuration_writes_retained_version_and_audit"],
        [_CM + "test_volunteer_posting_commands_apply_on_a_closed_event"])},
    ("events-programme-admin-volunteer-postings-detail", "PATCH"): {"states": _s(
        [_A + "test_contribution_staff_routes_cx11a_a3.py::test_contributor_configuration_writes_retained_version_and_audit"],
        [_CM + "test_volunteer_posting_commands_apply_on_a_closed_event"])},
    ("member-event-calendar-feed", "POST"): {"states": _s(
        [_A + "test_event_calendar_feeds.py::test_feed_is_one_time_bearer_and_rotation_and_revocation_are_immediate"],
        [_A + "test_calendar_feed_states_evtgd.py::test_a_revoked_event_feed_stays_dead_and_a_fresh_one_can_be_issued"])},
    ("member-event-calendar-feed", "DELETE"): {"states": _s(
        [_A + "test_event_calendar_feeds.py::test_feed_is_one_time_bearer_and_rotation_and_revocation_are_immediate"],
        [_A + "test_calendar_feed_states_evtgd.py::test_a_revoked_event_feed_stays_dead_and_a_fresh_one_can_be_issued"]),
        "tenancy": [_A + "test_event_calendar_feeds.py::test_feed_is_tenant_bound_module_gated_and_malformed_tokens_are_uniform_404"]},
    ("member-personal-calendar-feed", "DELETE"): {"states": _s(
        ["tests/l18_local/test_calendar_feeds.py::test_shift_feed_has_only_my_approved_shifts_and_rotation_revocation_and_switch_kill_links"],
        [_A + "test_calendar_feed_switch_cx2.py::test_personal_calendar_switch_refuses_without_changing_the_issued_token"])},
    ("member-event-speaker-claim", "POST"): {"states": _s(
        ["tests/p2_events/test_speakers.py::test_api_routes_list_search_assign_invite_remove_and_claim"],
        ["tests/p2_events/test_speaker_claim_states_evtgd.py::test_expired_removed_claimed_and_unknown_tokens_all_answer_the_same_404_and_write_nothing"]),
        "tenancy": ["tests/p2_events/test_speaker_claim_states_evtgd.py::test_expired_removed_claimed_and_unknown_tokens_all_answer_the_same_404_and_write_nothing"]},
    ("events-programme-admin-prizes-detail", "PATCH"): {
        "states_add": {"unawarded": ["tests/events/test_closed_event_tracks_evtgd.py::test_an_unawarded_prize_is_edited_once_and_a_foreign_manager_sees_a_missing_event"]},
        "tenancy": ["tests/events/test_closed_event_tracks_evtgd.py::test_an_unawarded_prize_is_edited_once_and_a_foreign_manager_sees_a_missing_event"]},
    ("events-programme-tenant-admin-copy-to-event", "POST"): {"states": _s(
        ["tests/events/test_certificate_inflight_switch_r23_cx11a.py::test_saved_template_and_library_commands_recheck_designer_before_locked_receipt_replay"],
        ["tests/events/test_library_states_evtgd.py::test_library_copy_to_event_applies_on_a_live_and_a_closed_event"])},
    ("events-programme-tenant-admin-list", "POST"): {"states": _s(
        ["tests/events/test_certificate_inflight_switch_r23_cx11a.py::test_saved_template_and_library_commands_recheck_designer_before_locked_receipt_replay"],
        ["tests/events/test_certificate_inflight_switch_r23_cx11a.py::test_library_reader_disables_designer_before_any_further_preparation_or_write"])},
    ("admin-event-series-detail", "PATCH"): {"states_add": {
        "published": [_A + "test_series_event_shift_states_evtgd.py::test_series_edit_applies_while_published_and_is_refused_once_terminal"],
        "cancelled": [_A + "test_series_event_shift_states_evtgd.py::test_series_edit_applies_while_published_and_is_refused_once_terminal"],
        "completed": [_A + "test_series_event_shift_states_evtgd.py::test_series_edit_applies_while_published_and_is_refused_once_terminal"]}},
    ("admin-event-cancel", "POST"): {"states_add": {
        "draft": [_A + "test_series_event_shift_states_evtgd.py::test_a_draft_event_cannot_be_cancelled"]}},
    ("events-programme-admin-shifts-detail", "PATCH"): {"states_add": {
        "open": [_A + "test_series_event_shift_states_evtgd.py::test_a_shift_is_edited_once_whether_it_is_open_or_closed"],
        "closed": [_A + "test_series_event_shift_states_evtgd.py::test_a_shift_is_edited_once_whether_it_is_open_or_closed"]}},
    ("member-event-orders", "POST"): {"states_add": {"closed_or_archived": ["tests/events/test_closed_event_orders_evtgd.py::test_a_closed_event_takes_no_new_quote_and_no_new_order"]}},
    ("member-event-order-quote", "POST"): {"states": _s(
        ["tests/events/test_orders.py::test_orders_off_is_refused_and_quote_matches_charge"],
        ["tests/events/test_closed_event_orders_evtgd.py::test_a_closed_event_takes_no_new_quote_and_no_new_order"])},
    ("member-order-attendees", "POST"): {"states_add": {"closed_or_archived": ["tests/events/test_closed_event_orders_evtgd.py::test_buyer_order_housekeeping_still_applies_on_a_closed_event"]}},
    ("member-order-chase", "POST"): {"states_add": {"closed_or_archived": ["tests/events/test_closed_event_orders_evtgd.py::test_buyer_order_housekeeping_still_applies_on_a_closed_event"]}},
    ("member-order-cancel", "POST"): {"states_add": {"closed_or_archived": ["tests/events/test_closed_event_orders_evtgd.py::test_buyer_order_housekeeping_still_applies_on_a_closed_event"]}},
    ("member-ticket-change-type", "POST"): {"states_add": {"closed_or_archived": ["tests/events/test_closed_event_orders_evtgd.py::test_ticket_type_change_is_refused_on_a_closed_event"]}},
    ("member-ticket-transfer", "POST"): {"states_add": {"closed_or_archived": ["tests/events/test_closed_event_orders_evtgd.py::test_transfer_claim_and_member_cancel_are_refused_on_a_closed_event"]}},
    ("member-ticket-transfer-accept", "POST"): {"states_add": {"closed_or_archived": ["tests/events/test_closed_event_orders_evtgd.py::test_transfer_claim_and_member_cancel_are_refused_on_a_closed_event"]}},
    ("events-programme-admin-teams-import-preview", "POST"): {"states": _s(["tests/events/test_teams_import_states_evtgd.py::test_team_import_previews_then_commits_once_on_a_live_and_a_closed_event"], ["tests/events/test_teams_import_states_evtgd.py::test_team_import_previews_then_commits_once_on_a_live_and_a_closed_event"])},
    ("events-programme-admin-teams-import-commit", "POST"): {"states": _s(["tests/events/test_teams_import_states_evtgd.py::test_team_import_previews_then_commits_once_on_a_live_and_a_closed_event"], ["tests/events/test_teams_import_states_evtgd.py::test_team_import_previews_then_commits_once_on_a_live_and_a_closed_event"])},
    ("public-event-ticket-shop", "POST"): {
        "states": _s(["tests/events/test_public_shop_states_evtgd.py::test_shop_access_codes_write_nothing_in_any_event_state"],
                     ["tests/events/test_public_shop_states_evtgd.py::test_shop_access_codes_write_nothing_in_any_event_state"]),
        "tenancy": ["tests/events/test_public_shop_states_evtgd.py::test_another_spaces_slug_with_this_token_is_the_same_404_as_a_missing_token"],
        "na": {"roles": "Public route (AllowAny): no role gate exists; anonymous callers are served by design and the read writes nothing (test cited under states)."}},
    ("member-event-stage-draft", "POST"): {"states": _s(["tests/events/staged_forms/test_http_states_evtgd.py::test_stage_draft_save_and_submit_apply_unless_the_event_is_cancelled"], ["tests/events/staged_forms/test_http_states_evtgd.py::test_stage_draft_save_and_submit_apply_unless_the_event_is_cancelled"])},
    ("member-event-stage-response", "PUT"): {"states": _s(["tests/events/staged_forms/test_http_states_evtgd.py::test_stage_draft_save_and_submit_apply_unless_the_event_is_cancelled"], ["tests/events/staged_forms/test_http_states_evtgd.py::test_stage_draft_save_and_submit_apply_unless_the_event_is_cancelled"])},
    ("member-event-stage-response-submit", "POST"): {"states": _s(["tests/events/staged_forms/test_http_states_evtgd.py::test_stage_draft_save_and_submit_apply_unless_the_event_is_cancelled", "tests/events/staged_forms/test_http.py::test_exact_response_replay_precedes_expensive_preparation"], ["tests/events/staged_forms/test_http_states_evtgd.py::test_stage_draft_save_and_submit_apply_unless_the_event_is_cancelled"])},
    ("member-event-stage-file-create", "POST"): {"states": _s(["tests/events/staged_forms/test_http_file_create_evtgd.py::test_stage_file_reservation_is_made_unless_the_event_is_cancelled"], ["tests/events/staged_forms/test_http_file_create_evtgd.py::test_stage_file_reservation_is_made_unless_the_event_is_cancelled"])},
    ("events-programme-library-artwork-reserve", "POST"): {"roles": [_AZ + "test_caller_without_standing_is_refused_before_the_body_is_read"]},
}


def apply(matrix):
    """Replace `states` of the keys above; fill `tenancy`/`roles` only where still uncovered (existing cells are kept)."""
    for key, states in STATES.items():
        if key in matrix:
            matrix[key]["states"] = {name: list(nodes) for name, nodes in states.items()}
            if matrix[key]["tenancy"] == "UNCOVERED":
                matrix[key]["tenancy"] = list(_OWNER_TENANCY[key])
    for key, nodes in _ROLES_ONLY.items():
        if key in matrix and matrix[key]["roles"] == "UNCOVERED":
            matrix[key]["roles"] = list(nodes)
    for key, cells in _TENANCY_ONLY.items():
        if key in matrix and matrix[key]["tenancy"] == "UNCOVERED":
            matrix[key]["tenancy"] = list(cells["tenancy"])
    for key, cells in _EXTRA.items():
        if key not in matrix:
            continue
        if "states" in cells:
            matrix[key]["states"] = {name: list(nodes) for name, nodes in cells["states"].items()}
        if "na" in cells:
            for cell, reason in cells["na"].items():
                if matrix[key][cell] == "UNCOVERED":
                    matrix[key]["na"][cell] = reason
        if "states_add" in cells:
            matrix[key]["states"].update({name: list(nodes) for name, nodes in cells["states_add"].items()})
        for cell in ("roles", "tenancy"):
            if cell in cells and matrix[key][cell] == "UNCOVERED":
                matrix[key][cell] = list(cells[cell])
