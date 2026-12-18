"""EVT-FINISH-2 promotion of the events cells EVT-FINISH left open (decisions 1123, 1150, 1215, 1224, 1232).

Chained from ``evtfin_evidence.apply`` (itself called at the end of every ``matrix_events*.py``). Only a cell that is still
UNCOVERED (and not a reviewed N/A) is filled from the new ``*_ef2.py`` tests, so it never widens another lane's cell. Not named
``matrix_*``, so the guard does not load it as a registry.
"""
from __future__ import annotations

from .matrix_kit import UNCOVERED

_S = "tests/events/test_states_ef2.py::"
_T = "tests/events/test_member_tickets_ef2.py::"
_M = "tests/events/test_member_surfaces_ef2.py::"
_A = "tests/events/test_staff_routes_ef2.py::"
_F = "tests/events/staged_forms/test_stage_file_tenancy_ef2.py::"
_DELAY_LIVE = _S + "test_a_live_event_or_series_applies_a_session_delay"
_DELAY_CLOSED = _S + "test_a_terminal_event_or_series_refuses_a_session_delay"
_CRED_LIVE = _S + "test_a_credential_is_rotated_then_revoked_on_a_published_or_completed_event"
_CRED_CLOSED = _S + "test_a_cancelled_event_refuses_a_credential_rotation_but_still_revokes"

STATES = {
    ("admin-event-website-delay", "POST"): {"live": [_DELAY_LIVE], "closed_or_archived": [_DELAY_CLOSED]},
    ("admin-series-website-delay", "POST"): {"live": [_DELAY_LIVE], "closed_or_archived": [_DELAY_CLOSED]},
    ("events-programme-admin-registrations-credential-revoke", "POST"): {
        "live": [_CRED_LIVE], "closed_or_archived": [_CRED_CLOSED]},
    ("events-programme-admin-registrations-credential-rotate", "POST"): {
        "live": [_CRED_LIVE], "closed_or_archived": [_CRED_CLOSED]},
    ("events-programme-member-presentation-detail", "PATCH"): {
        "closed_or_archived": [_M + "test_a_registered_member_saves_a_presentation_in_every_event_state"]},
}

ROLES = {
    ("events-programme-admin-prize-payouts-reverse", "POST"): [
        "tests/events/test_prize_roles_ef2.py::test_a_prize_payout_reversal_refuses_a_visitor_a_member_and_a_machine_manager"],
    ("member-event-orders", "POST"): [_T + "test_placing_an_order_refuses_an_anonymous_caller_and_takes_a_verified_buyer"],
    ("member-ticket-change-type", "POST"): [_T + "test_a_ticket_type_is_changed_only_by_the_holder"],
    ("member-ticket-transfer", "POST"): [_T + "test_a_ticket_transfer_is_offered_only_by_the_holder"],
}

_PERSONAL = _M + "test_personal_calendar_link_answers_a_person_with_no_standing_exactly_like_a_missing_space"
TENANCY = {
    ("events-programme-admin-application-reviews", "PATCH"): [
        _A + "test_an_application_review_answers_a_foreign_space_exactly_like_a_missing_event"],
    ("events-programme-admin-application-stage-review-submit", "POST"): [
        _A + "test_a_stage_review_submit_answers_a_foreign_space_exactly_like_a_missing_event"],
    ("events-programme-member-certificate-approve", "POST"): [
        _M + "test_certificate_approval_answers_another_member_exactly_like_a_missing_signatory"],
    ("events-programme-member-certificate-holder-name", "POST"): [
        _M + "test_holder_name_answers_another_member_exactly_like_a_missing_certificate"],
    ("events-programme-member-presentation-detail", "PATCH"): [
        _M + "test_a_presentation_answers_an_account_without_standing_exactly_like_a_missing_event"],
    ("member-collaborative-event-register", "POST"): [
        _M + "test_collaborative_registration_answers_an_uninvited_space_exactly_like_a_missing_event"],
    ("member-event-calendar-feed", "POST"): [
        _M + "test_event_calendar_link_issue_answers_another_space_exactly_like_a_missing_space"],
    ("member-personal-calendar-feed", "POST"): [_PERSONAL],
    ("member-personal-calendar-feed", "DELETE"): [_PERSONAL],
    ("member-event-orders", "POST"): [
        _T + "test_placing_an_order_answers_another_spaces_event_exactly_like_a_missing_event"],
    ("member-series-passes", "POST"): [
        _T + "test_a_series_pass_answers_another_spaces_series_exactly_like_a_missing_series"],
    ("member-ticket-claim", "POST"): [
        _T + "test_a_seat_claim_link_answers_an_unknown_or_used_token_alike_and_takes_the_right_holder"],
    ("member-ticket-transfer-accept", "POST"): [
        _T + "test_a_transfer_link_answers_an_unknown_or_used_token_alike_and_takes_the_right_holder"],
}
for _route in ("member-event-stage-file-create", "member-event-stage-file-complete"):
    TENANCY[(_route, "POST")] = [_F + "test_stage_file_routes_answer_a_stranger_exactly_like_a_missing_event"]
TENANCY[("member-event-stage-file-detail", "DELETE")] = [
    _F + "test_stage_file_routes_answer_a_stranger_exactly_like_a_missing_event"]


def apply(matrix):
    for key, entry in matrix.items():
        for state, nodes in STATES.get(key, {}).items():
            if state not in entry["na"] and entry["states"].get(state, UNCOVERED) == UNCOVERED:
                entry["states"][state] = list(nodes)
        if key in ROLES and entry["roles"] == UNCOVERED and "roles" not in entry["na"]:
            entry["roles"] = list(ROLES[key])
        if key in TENANCY and entry["tenancy"] == UNCOVERED and "tenancy" not in entry["na"]:
            entry["tenancy"] = list(TENANCY[key])
