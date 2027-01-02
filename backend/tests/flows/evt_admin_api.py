"""EVT-GAP-D promotion of the seeded `admin_api` event / volunteer / induction routes (decisions 1150, 1169).

Each `matrix_admin_api*.py` file calls ``apply(EDIT_FLOW_MATRIX)`` at its end; the entry of every key below replaces the
heuristic GENERATED-SEED one. Every node id is an existing test (grepped). This module is not named ``matrix_*`` so the
guard does not load it as a registry.
"""
from __future__ import annotations

from .matrix_kit import E

_GM = "tests/makerspaces/test_flow_member_volunteer_gmem3.py::"
_VR = "tests/admin_api/test_volunteer_roles_evtgd.py::"
_BR = "tests/admin_api/test_bridge_routes_cx11a_a1.py::test_verified_event_hours_import_retains_source_and_stops_disabled_effect_before_writes"
_BK = "tests/events/test_bulk_registration_preparation.py::"
_GATE = "tests/completeness/test_bulk_request_gate_787.py::"
_ROLES = _VR + "test_every_catalogue_role_gets_exactly_its_authority_on_the_volunteer_routes"
_ANON = _VR + "test_anonymous_is_refused_on_every_volunteer_route"
_IND = "tests/admin_api/test_induction_retired_evtgd.py::test_induction_routes_answer_410_to_every_caller_on_every_event_state"
_RETIRED = {
    "live": "Retired tombstone (RetiredCertificationView, decision 319 addendum): the 410 answers before authentication and any lookup, so no event state is ever read.",
    "closed_or_archived": "Retired tombstone: a cancelled or completed event answers the same 410 (proved in the test cited under seen).",
    "roles": "Retired tombstone: the same 410 for anonymous, member and space manager alike (proved in the test cited under seen).",
    "tenancy": "Retired tombstone: no id is resolved, so a foreign event id cannot differ from a missing one (proved in the test cited under seen).",
}


def _induction():
    return E("generic", na=dict(_RETIRED), seen=[_IND])


EVIDENCE = {
    ("admin-bulk-event-registrations", "POST"): E(
        "generic",
        states={"live": [_BK + "test_bulk_registration_decisions_prepare_all_events_and_issue_real_credentials",
                         _GATE + "test_partial_grants_pass_the_gate_and_fail_per_item"],
                "closed_or_archived": [_BK + "test_closed_second_event_fence_blames_affected_registration_and_restores",
                                       _BK + "test_later_invalid_registration_rolls_back_real_earlier_decision_and_credentials"]},
        roles=[_GATE + "test_staff_without_action_or_grant_gets_403_and_member_404",
               _GATE + "test_module_off_answers_ahead_of_the_staff_403"],
        tenancy=[_GATE + "test_foreign_only_and_missing_only_batches_are_indistinguishable",
                 _GATE + "test_grant_in_one_space_never_opens_a_batch_naming_another_spaces_rows"]),
    ("admin-event-induction", "POST"): _induction(),
    ("admin-event-induction-grant", "POST"): _induction(),
    ("admin-event-induction-unlink", "DELETE"): _induction(),
    ("admin-volunteer-hours", "POST"): E(
        "generic",
        states={"live": [_GM + "test_staff_logged_hours_are_approved_at_once_and_mint_a_credit"],
                "closed_or_archived": [_GM + "test_hours_for_an_account_outside_the_space_answer_exactly_like_a_missing_account",
                                       _GM + "test_every_volunteer_write_route_is_404_while_the_switch_is_off_and_keeps_the_rows"]},
        roles=[_ROLES, _ANON],
        tenancy=[_GM + "test_hours_for_an_account_outside_the_space_answer_exactly_like_a_missing_account"]),
    ("admin-volunteer-hours-decide", "POST"): E(
        "generic",
        states={"live": [_GM + "test_a_pending_entry_is_decided_once_and_a_second_decision_is_409_entry_not_pending"],
                "closed_or_archived": [_GM + "test_a_pending_entry_is_decided_once_and_a_second_decision_is_409_entry_not_pending",
                                       _GM + "test_every_volunteer_write_route_is_404_while_the_switch_is_off_and_keeps_the_rows"]},
        roles=[_ROLES, _ANON],
        tenancy=[_GM + "test_a_foreign_entry_and_a_missing_entry_answer_the_same_404_on_decide_and_void"]),
    ("admin-volunteer-credit-void", "POST"): E(
        "generic",
        states={"live": [_GM + "test_voiding_a_credit_is_200_once_then_idempotent_with_one_audit_row_and_a_used_credit_stays_used"],
                "closed_or_archived": [_GM + "test_voiding_a_credit_is_200_once_then_idempotent_with_one_audit_row_and_a_used_credit_stays_used",
                                       _GM + "test_every_volunteer_write_route_is_404_while_the_switch_is_off_and_keeps_the_rows"]},
        roles=[_ROLES, _ANON],
        tenancy=[_VR + "test_a_foreign_credit_and_a_missing_credit_get_the_same_404_on_void"]),
    ("admin-volunteer-hours-import", "POST"): E(
        "generic",
        states={"live": [_BR],
                "closed_or_archived": [_BR, _GM + "test_every_volunteer_write_route_is_404_while_the_switch_is_off_and_keeps_the_rows"]},
        roles=[_ROLES, _ANON],
        tenancy=[_BR],
        na={}),
}


def apply(matrix):
    """Replace the seeded entry of every key of this module that lives in ``matrix``."""
    for key, entry in EVIDENCE.items():
        if key in matrix:
            matrix[key] = entry
