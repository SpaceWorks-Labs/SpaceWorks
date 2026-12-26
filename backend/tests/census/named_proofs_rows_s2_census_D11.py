"""S2's rows of the hand-written proofs register: personal data, guardians, guests, cards and stocktake."""
_R = "tests/admin_api/test_route_refusals_d11.py::"
_S = "tests/admin_api/test_route_successes_d11.py::"
_OUT = _R + "test_signed_out_is_refused_and_nothing_is_written"
_STRANGER = _R + "test_a_stranger_is_refused_and_learns_nothing"
_OTHER = _R + "test_a_manager_of_another_space_is_refused"
_LINK = _R + "test_a_link_that_was_never_sent_changes_nothing"
_EXPORT = "tests/data_export/test_staff_prepared_export.py::"
_GUARDIAN = "tests/makerspaces/test_guardian_link_http_screens07.py::"
_INVITE = "tests/makerspaces/test_guest_staff_invites_2292.py::"
_GUEST = "tests/makerspaces/test_guest_invites_2290.py::"
_STOCK = "tests/operations/test_stocktake_cancel_fx_lending.py::"
_MAIL = "tests/accounts/test_email_change_2263.py::"
_SIGN = "tests/accounts/test_b12_r3_link.py::"
_HOST = "tests/fork_parity/test_lim_h1_hosting.py::"
_WALK = "tests/admin_api/test_walk_in_account_link_f7.py::"
_QUEUE = "tests/fork_parity/test_fx_h_machine_money.py::"
_MATERIAL = "tests/machines/test_material_catalogue.py::"
_TRANSFER = "tests/events/test_transfer_cancel_screens05r2.py::"
_PROJECT = "tests/showcase/test_project_invite_cancel_d11.py::"


def _row(success, *refused):
    return ((success,), (_OUT, _STRANGER, *refused))


PROOFS = {
    ("admin-guest-invitation-withdraw", "POST"): _row(
        _S + "test_a_withdrawn_guest_invitation_is_marked_and_audited_without_the_address", _OTHER),
    ("machine-materials", "POST"): _row(
        _MATERIAL + "test_material_and_intake_inputs_reject_ignored_fields_and_scope_foreign_keys",
        _MATERIAL + "test_material_write_foreign_type_refused_and_builtin_intake_protected", _OTHER),
    ("admin-machine-service-public-printer-queue", "POST"): _row(
        _QUEUE + "test_t9_printer_queue_setup_creates_or_activates_once",
        _QUEUE + "test_t9_printer_queue_conflict_and_authority_are_typed", _OTHER),
    ("admin-member-data-export", "POST"): _row(_EXPORT + "test_the_prepared_file_is_the_members_own_and_only_theirs", _OTHER),
    ("admin-member-data-export-download", "POST"): _row(
        _EXPORT + "test_a_walk_ins_file_is_handed_over_by_staff_and_audited", _OTHER),
    ("admin-member-erasure-record", "POST"): _row(_EXPORT + "test_a_recorded_erasure_waits_in_the_same_queue", _OTHER),
    ("admin-minor-guardian-link", "POST"): _row(
        _GUARDIAN + "test_staff_send_the_link_again_and_the_old_one_ends",
        _GUARDIAN + "test_staff_of_another_unit_or_space_cannot_send_the_link", _OTHER),
    ("admin-walk-in-account-link", "POST"): _row(
        _WALK + "test_a_walk_in_gets_a_link_redeems_it_once_and_keeps_their_record",
        _WALK + "test_refusals_roles_tenancy_and_the_daily_limit", _OTHER),
    ("admin-member-card-print-face", "POST"): _row(
        "tests/fork_parity/test_fx_o_member_screens.py::test_desk_print_faces_are_reads_and_the_record_call_is_idempotent"),
    ("admin-staff-card-print-face", "POST"): _row(_S + "test_a_recorded_staff_card_print_counts_once_and_is_audited"),
    ("hardware_requests:request-declare-lost", "POST"): _row(
        "tests/hardware_requests/test_command_roles_cx9_wp1r3b.py::test_every_staff_command_enforces_exact_role_union_and_audit"),
    ("admin-bookable-space-reactivate", "POST"): _row(
        "tests/fork_parity/test_fx_f_delivery_and_bookings.py::"
        "test_booking_reactivation_is_audited_and_grants_no_access_to_other_tenants"),
    ("stocktake-cancel", "POST"): _row(_STOCK + "test_cancel_an_open_session_changes_no_stock"),
    ("stocktake-count-line-delete", "DELETE"): _row(_STOCK + "test_remove_a_line_before_complete_but_not_after"),
    ("auth-email-change", "POST"): _row(
        _MAIL + "test_the_address_moves_on_confirmation_and_every_session_ends",
        _MAIL + "test_it_needs_a_recent_sign_in", _MAIL + "test_a_taken_address_answers_the_same"),
    ("auth-email-change-confirm", "POST"): _row(
        _MAIL + "test_the_address_moves_on_confirmation_and_every_session_ends",
        _MAIL + "test_the_link_works_once_and_only_for_who_asked"),
    ("auth-security-alerts-sign-in", "POST"): (
        (_SIGN + "test_a_lost_link_can_be_sent_again_until_one_is_used",),
        (_SIGN + "test_a_link_stops_after_a_day_or_a_credential_change",)),
    ("auth-walk-in-contact-confirm", "POST"): (
        ("tests/accounts/test_walk_in_contact_f1.py::test_a_walk_in_confirms_once_and_loan_mail_then_reaches_that_address_only",),
        (_LINK,)),
    ("member-event-registration-answers", "PATCH"): _row(
        "tests/events/test_registration_answer_edit_v2.py::test_the_member_corrects_their_own_answers_and_nobody_elses",
        "tests/answer_contracts/test_answer_edits.py::test_the_member_route_is_the_owners_alone"),
    ("member-ticket-transfer", "DELETE"): _row(
        _TRANSFER + "test_a_cancelled_offer_cannot_be_accepted_and_says_so", _TRANSFER + "test_only_the_holder_cancels"),
    ("member-guardian-consents", "POST"): _row(
        _GUARDIAN + "test_the_link_connects_the_right_account_once_and_the_guardian_signs",
        _GUARDIAN + "test_a_later_address_change_ends_the_link"),
    ("member-guardian-leave", "POST"): _row(_GUARDIAN + "test_the_connected_account_can_say_it_is_not_the_guardian"),
    ("member-guest-invitation-accept", "POST"): _row(
        _INVITE + "test_the_pass_exists_only_after_the_person_accepts",
        _INVITE + "test_an_address_nobody_confirmed_and_another_person_see_and_accept_nothing"),
    ("member-sponsored-invite-withdraw", "POST"): _row(
        _GUEST + "test_taking_back_answers_the_same_and_frees_the_place",
        _GUEST + "test_one_member_cannot_take_back_what_another_invited"),
    ("member-project-pending-invite", "DELETE"): _row(
        _PROJECT + "test_the_owner_cancels_a_pending_project_invitation",
        _PROJECT + "test_somebody_elses_invitation_answers_like_a_missing_one"),
    ("public-hosting-request-resend-confirmation", "POST"): (
        (_HOST + "test_expired_confirmation_rotates_and_emails_only_the_original_address",),
        (_LINK, _HOST + "test_resend_preserves_fresh_links_and_cannot_revive_old_requests")),
}
