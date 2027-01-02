"""D11 proofs for event, card, machine, presence, payment, lending, setup and stocktake writes."""

_NEW = "tests/flows/test_d11_writes_g.py"
_OUT = f"{_NEW}::test_signed_out_callers_are_refused_before_anything_is_looked_up"
_F11 = "tests/flows/test_flow_b01r2_routes.py"
_BACK = "tests/events/test_paid_place_money_back.py"
_PLAIN = f"{_NEW}::test_setup_areas_and_card_erasure_are_refused_to_a_plain_member"
_SPONSOR = "tests/fork_parity/test_lim_g_event_sponsors.py"
_BOARD = "tests/machines/test_persona_fx_machines_board.py"
_AREAS = "tests/makerspaces/test_setup_areas_web.py"
_REMIND = "tests/hardware_requests/test_manual_reminders_fx_lending.py"
_COUNT_OK = "tests/operations/test_stocktake_routes_cx11b_g4.py::test_stocktake_discipline_route_effect_and_retention"
_COUNT_NO = ("tests/operations/test_stocktake_roles_cx9_wp1r3a.py::"
             "test_every_discipline_method_for_every_registered_role_has_exact_effect_or_refusal")

_SPONSORS = ((f"{_SPONSOR}::test_sponsor_crud_replays_commands_and_audits_every_write",),
             (f"{_SPONSOR}::test_sponsor_permission_event_binding_and_protected_history", _OUT))

PROOFS = {
    ("admin-event-id-card-reissue", "POST"): (
        (f"{_NEW}::test_staff_issue_a_revoked_event_card_again",),
        (f"{_F11}::test_event_id_card_reissue_is_refused_to_outsiders", _OUT)),
    ("admin-event-order-seat-give-back", "POST"): (
        (f"{_BACK}::test_staff_give_back_only_the_empty_place",),
        (f"{_BACK}::test_only_the_event_team_may_give_a_place_back",
         f"{_BACK}::test_event_staff_of_another_space_get_the_answer_for_a_missing_order", _OUT)),
    ("admin-event-registration-requote", "POST"): (
        ("tests/events/test_b14_r2_quote_currency.py::"
         "test_a_waiting_quote_in_the_old_currency_is_not_charged_until_quoted_again",),
        (f"{_F11}::test_requoting_a_registration_is_refused_to_outsiders_and_when_cancelled", _OUT)),
    ("admin-event-badge-desk", "POST"): (
        ("tests/events/test_unit_scope_wider_1_badges.py::"
         "test_the_persons_own_code_prints_one_badge_with_the_printed_parts_only",),
        (f"{_NEW}::test_the_badge_desk_scan_is_concealed_from_a_member_and_another_space", _OUT)),
    ("events-programme-admin-shift-signup-no-show", "POST"): (
        ("tests/events/test_shift_no_show_b01.py::test_staff_record_a_no_show_only_after_the_shift_ends",),
        (f"{_NEW}::test_a_no_show_is_refused_to_a_member_and_concealed_from_another_space", _OUT)),
    ("events-programme-admin-sponsors-list", "POST"): _SPONSORS,
    ("events-programme-admin-sponsors-detail", "DELETE"): _SPONSORS,
    ("events-programme-admin-sponsors-detail", "PATCH"): _SPONSORS,
    ("admin-id-programme-card-erase", "POST"): (
        ("tests/card_designs/test_programme_card_staff_erase.py::test_an_imported_card_is_blanked_and_revoked",),
        ("tests/card_designs/test_programme_card_staff_erase.py::"
         "test_a_linked_card_another_space_and_a_superadmin_without_a_window_are_refused", _PLAIN, _OUT)),
    ("admin-machine-service-request-close-failed", "POST"): (
        (f"{_BOARD}::test_close_takes_a_decided_job_out_of_needs_a_decision_once_r2_f2",),
        (f"{_BOARD}::test_close_refuses_a_job_that_does_not_wait_on_staff_r2_f2",
         f"{_BOARD}::test_a_lead_outside_the_jobs_machine_type_gets_404_r2_f2",
         f"{_F11}::test_closing_a_failed_job_is_concealed_from_another_space", _OUT)),
    ("admin-machine-required-quiz", "PATCH"): (
        ("tests/fork_parity/test_lim_h2_quiz.py::"
         "test_pass_required_for_an_open_machine_and_type_without_another_eligible_machine",),
        (f"{_F11}::test_required_quiz_refuses_outsiders_and_a_retired_machine", _OUT)),
    ("admin-presence-my-screen-privacy", "PATCH"): (
        ("tests/fork_parity/test_lim_h1_screen_privacy.py::"
         "test_staff_can_hide_their_check_in_from_screens_and_counts_without_hiding_it_from_staff",),
        (_OUT,)),  # The member, foreign-space and bad-body refusals are in the success test itself.
    ("price-drop-open-item-settle", "POST"): (
        (f"{_NEW}::test_a_finance_approver_settles_an_open_price_drop_item_once",),
        (f"{_NEW}::test_a_price_drop_item_is_not_settled_by_outsiders", _OUT)),
    ("hardware_requests:staff-send-reminders", "POST"): (
        (f"{_REMIND}::test_staff_remind_three_loans_once_per_day",),
        (f"{_REMIND}::test_a_foreign_loan_refuses_the_whole_call",
         f"{_F11}::test_manual_reminders_refuse_outsiders_and_a_returned_loan", _OUT)),
    ("admin-makerspace-setup-areas", "POST"): (
        (f"{_AREAS}::test_ticking_membership_equals_the_installer",),
        (f"{_AREAS}::test_only_the_spaces_own_manager_may_choose_and_only_known_areas", _PLAIN, _OUT)),
    ("stocktake-schedules", "POST"): ((_COUNT_OK,), (_COUNT_NO, _OUT)),
    ("stocktake-schedule-detail", "DELETE"): ((_COUNT_OK,), (_COUNT_NO, _OUT)),
}
