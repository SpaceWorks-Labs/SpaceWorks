"""EVT-FINISH promotion of the events cells the earlier lanes left open (decisions 1123, 1150, 1172, 1207, 1211, 1224).

Each ``matrix_events*.py`` calls ``apply(EDIT_FLOW_MATRIX)`` at its very end, after the EVT-GAP-B2, EVT-GAP-D and EVT-ROLES
steps. Only a cell that is still UNCOVERED (and not a reviewed N/A) is filled, from the new ``*_evtfin.py`` tests, so it never
widens or reorders a cell another lane covered. Not named ``matrix_*``, so the guard does not load it as a registry.
"""
from __future__ import annotations

from .matrix_kit import UNCOVERED

_S = "tests/events/test_states_finish_evtfin.py::"
_S2 = "tests/events/test_states_finish2_evtfin.py::"
_O = "tests/events/test_closed_event_orders_evtgd.py::"
_R = "tests/events/test_roles_finish_evtfin.py::"
_LOAN_LINK = _S + "test_a_direct_loan_is_linked_only_to_an_open_event"
_LOAN_UNLINK = _S + "test_a_direct_loan_event_link_is_removed_in_every_event_state"
_BULK = _S + "test_card_job_preview_and_bulk_job_apply_in_every_event_state"
_COST = _S + "test_a_machine_use_cost_is_approved_in_every_event_state"
_USE = _S + "test_a_machine_use_session_is_linked_only_to_an_open_event_and_unlinked_in_every_state"
_CTX_ROLES = _R + "test_event_context_writes_refuse_a_visitor_a_plain_member_and_a_machine_manager"
_R2 = "tests/events/test_roles_finish2_evtfin.py::"
_WS_ROLES = _R2 + "test_workshop_machine_unlink_and_replace_refuse_a_visitor_a_member_and_a_machine_manager"
_MU_ROLES = _R2 + "test_machine_use_cost_and_event_refuse_a_visitor_a_member_and_a_machine_manager"
_LIBRARY = ("a space-library template, not an event: its edit rules read no event status, so neither a live nor a closed "
            "event variant of it exists (library behaviour: tests/events/programme/certificates/test_library_artwork_copy.py)")


def _single(test):
    return {"live": [test], "closed_or_archived": [test]}


STATES = {
    ("admin-direct-loan-event-context", "PUT"): _single(_LOAN_LINK),
    ("admin-direct-loan-event-context", "DELETE"): _single(_LOAN_UNLINK),
    ("admin-event-booking-link", "POST"): _single(_S + "test_an_existing_booking_is_linked_only_to_a_draft_or_published_event"),
    ("admin-event-broadcast-queue", "POST"): {"closed_or_archived": [_S + "test_a_legacy_broadcast_draft_is_queued_in_every_event_state"]},
    ("admin-event-card-job-preview", "POST"): {"closed_or_archived": [_BULK]},
    ("admin-event-card-jobs", "POST"): {"closed_or_archived": [_BULK]},
    ("admin-event-machine-use-cost", "POST"): _single(_COST),
    ("admin-machine-use-event", "PUT"): {"closed_or_archived": [_USE]},
    ("event-check-in-station-badge-receipts", "POST"): {
        "closed_or_archived": [_S2 + "test_station_badge_receipts_are_recorded_in_every_event_state"]},
    ("events-programme-tenant-admin-import-event", "POST"): _single(
        _S2 + "test_a_saved_certificate_revision_is_imported_into_the_library_in_every_event_state"),
    ("member-event-feedback", "POST"): _single(_S2 + "test_member_feedback_is_taken_unless_the_event_is_cancelled"),
    ("public-event-feedback", "POST"): {
        "closed_or_archived": [_S2 + "test_public_feedback_is_taken_unless_the_event_is_cancelled"]},
    ("member-order-seat-claim", "POST"): {
        "live": [_O + "test_buyer_takes_their_own_seat_on_a_live_event"],
        "closed_or_archived": [_O + "test_buyer_cannot_take_their_own_seat_on_a_closed_event"]},
}

NA_STATES = {  # (route, verb): reason, applied to every still-open state
    ("events-programme-library-artwork-reserve", "POST"): _LIBRARY,
    ("events-programme-library-artwork-finalize", "POST"): _LIBRARY,
    ("events-programme-tenant-admin-detail", "PATCH"): _LIBRARY,
}

ROLES = {
    ("admin-direct-loan-event-context", "PUT"): [_CTX_ROLES],
    ("admin-direct-loan-event-context", "DELETE"): [_CTX_ROLES],
    ("admin-request-event-context", "PUT"): [_CTX_ROLES],
    ("admin-request-event-context", "DELETE"): [_CTX_ROLES],
    ("admin-event-workshop-machine-link", "DELETE"): [_WS_ROLES],
    ("admin-event-workshop-machine-replacement", "POST"): [_WS_ROLES],
    ("admin-event-machine-use-cost", "POST"): [_MU_ROLES],
    ("admin-machine-use-event", "PUT"): [_MU_ROLES],
}

_T = "tests/events/test_tenancy_finish_evtfin.py::"
TENANCY = {
    ("admin-event-card-scan", "POST"): [_T + "test_card_scan_answers_a_foreign_manager_exactly_like_a_missing_event"],
    ("admin-event-certificate-reissue", "POST"): [
        _T + "test_certificate_reissue_answers_a_foreign_manager_exactly_like_a_missing_certificate"],
    ("member-event-feedback", "POST"): [
        _T + "test_member_feedback_answers_an_unrelated_account_exactly_like_a_missing_registration"],
    ("public-event-feedback", "POST"): [_T + "test_public_feedback_answers_a_wrong_space_slug_exactly_like_a_missing_token"],
}

# EVT-CITE (decision 1228): these "closed" cells cited tests that only prove a switch-off, not a cancelled or completed event.
RESET_CLOSED = {("events-programme-member-crew-signup", "POST"), ("events-programme-member-presentation-detail", "PATCH")}
STATES[("events-programme-member-crew-signup", "POST")] = {
    "closed_or_archived": [_T + "test_crew_signup_is_taken_only_while_the_event_is_open"]}


def apply(matrix):
    for key, entry in matrix.items():
        if key in RESET_CLOSED and "closed_or_archived" not in entry["na"]:
            entry["states"]["closed_or_archived"] = UNCOVERED
        for state, nodes in STATES.get(key, {}).items():
            if state not in entry["na"] and entry["states"].get(state, UNCOVERED) == UNCOVERED:
                entry["states"][state] = list(nodes)
        if key in NA_STATES:
            for state in ("live", "closed_or_archived"):
                if state not in entry["na"] and entry["states"].get(state, UNCOVERED) == UNCOVERED:
                    entry["na"][state] = NA_STATES[key]
        if key in ROLES and entry["roles"] == UNCOVERED and "roles" not in entry["na"]:
            entry["roles"] = list(ROLES[key])
        if key in TENANCY and entry["tenancy"] == UNCOVERED and "tenancy" not in entry["na"]:
            entry["tenancy"] = list(TENANCY[key])
    from .ef2_evidence import apply as _apply_ef2  # EVT-FINISH-2 (decision 1232): chained, fills only what is still open

    _apply_ef2(matrix)
