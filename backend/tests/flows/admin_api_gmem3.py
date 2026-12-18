"""GAP-MEMBER3 promotion of the seeded `admin_api` membership / guardian / minor / day-pass / volunteer routes (1150).

Same pattern as ``platform_admin_api.py``: each ``matrix_admin_api*.py`` calls ``apply(EDIT_FLOW_MATRIX)`` at its end;
the entries are MERGED into the keys that file owns (``evidence_merge.merge``). Every node id is an existing test. The
roles and foreign-id cells cite GAP-MEMBER2's sweep (``test_role_sweep_gmem.py``) where its pin is a real refusal and
this lane's real-object probes where the sweep's fake-id probe only proves a 404.
"""
from __future__ import annotations

from .evidence_merge import ANON, FOREIGN, member_refusal, merge

_T = "tests/makerspaces/"
_JL = _T + "test_flow_member_join_lifecycle_gmem3.py::"
_MI = _T + "test_flow_member_minors_http_gmem3.py::"
_DP = _T + "test_flow_member_day_pass_gmem3.py::"
_VO = _T + "test_flow_member_volunteer_gmem3.py::"
_DK = _T + "test_flow_member_desk_gmem3.py::"
_L4 = _T + "test_l4_desk.py::"


def _e(key, live, closed, *, probe=(), ten=(), space=True, anon=True):
    roles = ([ANON] if anon else []) + member_refusal(key) + list(probe)
    tenancy = ([FOREIGN] if space else []) + list(ten)
    spec = {"states": {"live": list(live), "closed_or_archived": list(closed)}}
    if roles:
        spec["roles"] = roles
    if tenancy:
        spec["tenancy"] = tenancy
    return key, spec


_PLAIN = _JL + "test_a_plain_member_is_refused_on_a_real_request_and_nothing_changes"
_FOREIGN_REQ = _JL + "test_a_request_of_another_space_answers_exactly_like_a_missing_one_on_every_lifecycle_route"
_HOLD = _JL + "test_hold_parks_a_pending_request_and_refuses_one_that_is_already_closed_or_held"
_HOLD_OFF = _JL + "test_hold_is_a_404_while_its_switch_is_off_and_unhold_still_works"
_UNHOLD = _JL + "test_unhold_restores_the_previous_state_once_and_refuses_a_request_that_is_not_held"
_CHANGES = _JL + "test_request_changes_sends_a_pending_request_back_and_refuses_a_closed_one"
_REVOKE = _JL + "test_revoking_a_request_declines_it_and_a_second_revoke_is_an_idempotent_200_with_one_audit_row"
_LINK = _DK + "test_an_invite_link_is_created_used_and_revoked_and_a_revoked_link_admits_nobody"
_REMIND = _DK + "test_a_reminder_skips_a_member_with_no_term_and_a_member_of_another_space_without_sending"
_MI_FOREIGN = _MI + "test_a_missing_profile_and_a_profile_of_another_space_answer_the_same_404_on_clear_and_consent"
_MI_REVOKE = _MI + "test_revoking_a_consent_is_200_once_then_idempotent_and_a_foreign_consent_is_the_missing_404"
_MI_CLEAR = _MI + "test_clearing_a_minor_is_200_once_and_a_second_clear_is_idempotent_with_one_audit_row"
_MI_CONSENT = _MI + "test_a_desk_consent_is_201_and_is_refused_409_when_no_terms_are_published"
_MI_TERMS = _MI + "test_publishing_guardian_terms_is_201_supersedes_the_old_text_and_refuses_a_repeated_version"
_DP_LIFE = _DP + "test_create_edit_and_archive_a_free_product_then_refuse_every_further_edit"
_DP_OFF = _DP + "test_every_day_pass_product_route_is_404_while_the_switch_is_off"
_DP_FOREIGN = _DP + "test_a_missing_product_and_a_product_of_another_space_answer_the_same_404"
_VO_FOREIGN = _VO + "test_a_foreign_entry_and_a_missing_entry_answer_the_same_404_on_decide_and_void"
_VO_DECIDE = _VO + "test_a_pending_entry_is_decided_once_and_a_second_decision_is_409_entry_not_pending"
_VO_VOID = _VO + "test_voiding_a_credit_is_200_once_then_idempotent_with_one_audit_row_and_a_used_credit_stays_used"
_VO_OFF = _VO + "test_every_volunteer_write_route_is_404_while_the_switch_is_off_and_keeps_the_rows"
_BULK_ANON = _DK + "test_bulk_decide_and_return_policy_refuse_anonymous_and_hide_a_foreign_space"

SPEC = dict([
    _e(("admin-membership-request-hold", "POST"), [_HOLD], [_HOLD, _HOLD_OFF], probe=[_PLAIN], ten=[_FOREIGN_REQ]),
    _e(("admin-membership-request-unhold", "POST"), [_UNHOLD, _HOLD_OFF], [_UNHOLD], probe=[_PLAIN], ten=[_FOREIGN_REQ]),
    _e(("admin-membership-request-changes", "POST"), [_CHANGES], [_CHANGES], probe=[_PLAIN], ten=[_FOREIGN_REQ]),
    _e(("admin-membership-request-revoke", "POST"), [_REVOKE], [_REVOKE], probe=[_PLAIN], ten=[_FOREIGN_REQ], space=False),
    _e(("admin-membership-join-requests-bulk-decide", "POST"),
       [_L4 + "test_bulk_decide_handles_each_request_on_its_own"],
       [_JL + "test_bulk_decide_refuses_an_already_decided_row_and_leaves_it_unchanged"],
       probe=[_PLAIN, _BULK_ANON], ten=[_BULK_ANON], space=False, anon=False),
    _e(("admin-membership-invite-link-revoke", "POST"), [_LINK], [_LINK],
       probe=[_DK + "test_a_plain_member_is_refused_on_a_real_link_and_it_stays_live"],
       ten=[_DK + "test_a_foreign_link_answers_the_missing_404_and_stays_live"], space=False),
    _e(("admin-membership-invite-links", "POST"),
       [_L4 + "test_invite_link_admits_to_an_invite_only_space_until_used_up"],
       [_L4 + "test_invite_link_admits_to_an_invite_only_space_until_used_up",
        _DK + "test_the_invite_link_use_limit_is_validated_at_the_boundary"]),
    _e(("admin-membership-renewal-reminders", "POST"), [_REMIND],
       [_REMIND, _L4 + "test_worklist_and_one_reminder_per_member_per_day"], ten=[_REMIND]),
    _e(("admin-minors", "POST"),
       [_MI + "test_recording_a_minor_is_201_and_a_second_record_updates_the_same_profile_without_a_duplicate"],
       [_MI + "test_recording_refuses_an_adult_birth_date_and_a_switched_off_capability_exactly"]),
    _e(("admin-minor-clear", "POST"), [_MI_CLEAR], [_MI_CLEAR], ten=[_MI_FOREIGN]),
    _e(("admin-minor-consent-record", "POST"), [_MI_CONSENT],
       [_MI_CONSENT, _MI + "test_a_desk_consent_requires_the_explicit_acceptance"], ten=[_MI_FOREIGN]),
    _e(("admin-guardian-consent-revoke", "POST"), [_MI_REVOKE], [_MI_REVOKE], ten=[_MI_REVOKE]),
    _e(("admin-guardian-terms", "POST"), [_MI_TERMS], [_MI_TERMS]),
    _e(("admin-day-pass-products", "POST"), [_DP_LIFE],
       [_DP + "test_a_priced_product_is_recorded_as_money_owed_and_a_negative_price_is_refused", _DP_OFF]),
    _e(("admin-day-pass-product", "PATCH"), [_DP_LIFE], [_DP_LIFE], ten=[_DP_FOREIGN]),
    _e(("admin-day-pass-product-archive", "POST"), [_DP_LIFE], [_DP_LIFE, _DP_OFF], ten=[_DP_FOREIGN]),
    _e(("admin-volunteer-hours", "POST"),
       [_VO + "test_staff_logged_hours_are_approved_at_once_and_mint_a_credit"],
       [_VO + "test_hours_for_an_account_outside_the_space_answer_exactly_like_a_missing_account", _VO_OFF]),
    _e(("admin-volunteer-hours-decide", "POST"), [_VO_DECIDE], [_VO_DECIDE], ten=[_VO_FOREIGN]),
    _e(("admin-volunteer-credit-void", "POST"), [_VO_VOID], [_VO_VOID], ten=[_VO_FOREIGN]),
])


def apply(matrix):
    from .makerspaces_gmem3 import sweep

    from .evidence_gm3x import apply as gm3x

    merge(matrix, SPEC)
    sweep(matrix)
    gm3x(matrix)
