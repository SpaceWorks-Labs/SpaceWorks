"""Edit-flow entries for write routes that reached the URL conf without one (backend-B01-r2 F11).

Every cell cites a test that drives the route (or, for a command or admin action, the service behind it).
"""
from __future__ import annotations

from tests.flows.matrix_kit import E

_F = "tests/flows/test_flow_b01r2_routes.py::"
_PTR = "tests/flows/test_flow_b01r2_platform_reports.py::test_platform_export_is_queued_ticketed_downloaded_and_refused"
_CMD = "tests/flows/test_flow_b01r2_commands.py::"
_P = "tests/fork_parity/"
_REPORT = _P + "test_lim_h2_reports.py::test_estimate_job_and_stream_reuse_report_filters_and_live_authority"
_EXPORTS = _P + "test_lim_h2_report_exports.py::"
_AGG = _EXPORTS + "test_aggregate_exports_render_all_eligible_spaces_and_recheck_eligibility"
_TICKET = _EXPORTS + "test_browser_attachment_ticket_is_one_use_and_follows_session_revocation"
_ROLE_CENSUS = "tests/census/test_report_export_roles_census_D07.py::test_report_export_roles_recheck_the_live_action_and_own_the_job"
_TENANT_CENSUS = "tests/census/test_tenancy_census_D07.py::test_each_staff_operation_conceals_foreign_and_missing_tenant"
_UNITS = "tests/inventory/test_asset_routes_cx9_wp1r3a.py::"
_SPONSOR_CRUD = _P + "test_lim_g_event_sponsors.py::test_sponsor_crud_replays_commands_and_audits_every_write"
_SPONSOR_DENY = _P + "test_lim_g_event_sponsors.py::test_sponsor_permission_event_binding_and_protected_history"
_BOARD = "tests/machines/test_persona_fx_machines_board.py::"
_STOCK = "tests/operations/test_stocktake_cancel_fx_lending.py::"
_LOST = "tests/hardware_requests/test_declare_lost_fx_lending.py::"
_REMIND = "tests/hardware_requests/test_manual_reminders_fx_lending.py::"
_CONSENT = "tests/makerspaces/test_community_routes_cx11a_a4.py::test_guardian_sign_revoke_page_and_minor_own_status_retained"

_GLOBAL = "The platform superadmin addresses any space or row by design; every other actor is refused by role."
_NO_TENANT = "Deployment-level object managed by the platform superadmin; there is no tenant id in the path."
_NEW_ROW = "Creates a new row; there is no earlier object state to refuse."
_HOST = {"roles": "Host-side operator command (shell access is the gate); there is no HTTP role.",
         "tenancy": "Host-side operator command; it is not addressed by a tenant id."}


def _g(live, closed=None, roles=None, tenancy=None, na=None):
    states = {"live": [live]}
    if closed:
        states["closed_or_archived"] = [closed]
    return E("generic", states=states, na=na, roles=roles and [roles], tenancy=tenancy and [tenancy])


def _cmd(run, rerun):
    return E("Command", states={"run": [run], "rerun_idempotent": [rerun]}, na=_HOST)


_ROOM = _P + "test_fx_f_delivery_and_bookings.py::test_booking_reactivation_is_audited_and_grants_no_access_to_other_tenants"
_QUEUE = _P + "test_fx_h_machine_money.py::test_t9_printer_queue_conflict_and_authority_are_typed"
_PURGE = _P + "test_lim_h3_modules.py::test_module_purge_counts_cascades_and_only_deletes_after_superadmin_confirmation"
_RETRY = _P + "test_fx_x_ops.py::test_sf37_retry_sends_only_failed_announcement_recipients"
_HOSTING = _P + "test_fx_u_people_workflows.py::test_hosting_links_can_be_reissued_after_mail_failure"
_PRIVACY = _P + "test_lim_h1_screen_privacy.py::test_staff_can_hide_their_check_in_from_screens_and_counts_without_hiding_it_from_staff"
_INVITE = _P + "test_lim_h1_showcase.py::test_owner_lists_and_cancels_pending_teammate_invitation"
_CONFIRM = _P + "test_lim_h1_hosting.py::test_resend_preserves_fresh_links_and_cannot_revive_old_requests"
_REISSUE = "tests/events/test_id_cards_revoked_b02.py::test_a_revoked_card_is_not_issued_again_until_staff_reissue_it"
_QUIZ = _P + "test_lim_h2_quiz.py::test_pass_required_for_an_open_machine_and_type_without_another_eligible_machine"
_BULK = "tests/operations/test_persona_fx_lending_labels.py::test_thirty_selected_items_join_a_batch_in_one_call"
_PII = "tests/card_designs/test_superadmin_pii_window_cards.py::test_staff_card_outputs_require_platform_pii_window"
_FACE = _P + "test_fx_o_member_screens.py::test_desk_print_faces_are_reads_and_the_record_call_is_idempotent"

_ANSWERS = "tests/events/test_registration_answer_edit_v2.py::test_the_member_corrects_their_own_answers_and_nobody_elses"
_MEMBER_ONLY = "Member route: the signed-in member acts on their own record; there is no staff role gate."
_PUBLIC = "Public route: the single-use token is the gate; there is no role or tenant id."
_AGGREGATE = "Aggregate route over every eligible space; there is no tenant id in the path."

EDIT_FLOW_MATRIX = {
    ("admin-bookable-space-reactivate", "POST"): _g(
        _ROOM, _ROOM, _F + "test_room_reactivation_is_refused_below_manager", _ROOM),
    ("admin-event-id-card-reissue", "POST"): E(
        "EventIdCard", states={"active": [_REISSUE], "revoked": [_REISSUE]},
        roles=[_F + "test_event_id_card_reissue_is_refused_to_outsiders"],
        tenancy=[_F + "test_event_id_card_reissue_is_refused_to_outsiders"]),
    ("admin-inventory-asset-retire", "POST"): _g(
        _P + "test_fx_c_units_qr.py::test_t04_retires_exactly_one_unit_revokes_its_qr_and_frees_quota",
        _P + "test_fx_c_units_qr.py::test_t04_retires_exactly_one_unit_revokes_its_qr_and_frees_quota",
        _UNITS + "test_every_unit_method_for_every_registered_role",
        _UNITS + "test_every_unit_method_checks_standing_before_the_module_switch"),
    ("admin-machine-required-quiz", "PATCH"): E(
        "Machine", states={"active": [_QUIZ],
                           "retired": [_F + "test_required_quiz_refuses_outsiders_and_a_retired_machine"]},
        roles=[_F + "test_required_quiz_refuses_outsiders_and_a_retired_machine"],
        tenancy=[_F + "test_required_quiz_refuses_outsiders_and_a_retired_machine"]),
    ("admin-machine-service-public-printer-queue", "POST"): _g(
        _P + "test_fx_h_machine_money.py::test_t9_printer_queue_setup_creates_or_activates_once",
        _P + "test_fx_h_machine_money.py::test_t9_printer_queue_setup_creates_or_activates_once", _QUEUE, _QUEUE),
    ("admin-machine-service-request-close-failed", "POST"): _g(
        _BOARD + "test_close_takes_a_decided_job_out_of_needs_a_decision_once_r2_f2",
        _BOARD + "test_close_refuses_a_job_that_does_not_wait_on_staff_r2_f2",
        _BOARD + "test_a_lead_outside_the_jobs_machine_type_gets_404_r2_f2",
        _F + "test_closing_a_failed_job_is_concealed_from_another_space"),
    ("admin-member-card-print-face", "POST"): E(
        "MemberCard", states={"active": [_FACE],
                              "revoked": [_F + "test_member_card_face_is_refused_to_outsiders_and_for_a_revoked_card"]},
        roles=[_F + "test_member_card_face_is_refused_to_outsiders_and_for_a_revoked_card"],
        tenancy=[_F + "test_member_card_face_is_refused_to_outsiders_and_for_a_revoked_card"]),
    ("admin-staff-card-print-face", "POST"): E(
        "StaffCard", states={"active": [_PII],
                             "revoked": [_F + "test_staff_card_face_is_refused_to_outsiders_and_for_a_revoked_card"]},
        roles=[_F + "test_staff_card_face_is_refused_to_outsiders_and_for_a_revoked_card"],
        tenancy=[_F + "test_staff_card_face_is_refused_to_outsiders_and_for_a_revoked_card"]),
    ("admin-module-purge", "POST"): _g(
        _PURGE, _PURGE, _F + "test_platform_writes_are_refused_below_superadmin", na={"tenancy": _GLOBAL}),
    ("admin-platform-announcement-retry-email", "POST"): _g(
        _RETRY, _RETRY, _F + "test_platform_writes_are_refused_below_superadmin", na={"tenancy": _NO_TENANT}),
    ("admin-platform-hosting-request-resend-link", "POST"): _g(
        _HOSTING, _HOSTING, _F + "test_platform_writes_are_refused_below_superadmin", na={"tenancy": _NO_TENANT}),
    ("control-action", "hosting_requests.hostingrequest.resend_links_selected"): E(
        "AdminAction",
        states={"allowed_rows": ["tests/hosting_requests/test_resubmit_link_expiry.py::test_a_resent_link_works_again"],
                "refused_rows": [_F + "test_a_link_is_not_resent_for_a_request_that_has_none"]},
        na={"tenancy": _NO_TENANT},
        roles=[_F + "test_a_link_is_not_resent_for_a_request_that_has_none"]),
    ("public-hosting-request-resend-confirmation", "POST"): _g(
        _CONFIRM, _CONFIRM, na={"roles": _PUBLIC, "tenancy": _PUBLIC}),
    ("admin-presence-my-screen-privacy", "PATCH"): _g(
        _PRIVACY, roles="tests/census/test_screen_privacy_roles_census_D07.py::"
        "test_screen_privacy_writes_only_the_local_staff_members_own_preference",
        tenancy=_PRIVACY, na={"closed_or_archived": "A preference is one row per person with a default; it has no archived state."}),
    **{("events-programme-admin-sponsors-detail", method): _g(_SPONSOR_CRUD, _SPONSOR_CRUD, _SPONSOR_DENY, _SPONSOR_DENY)
       for method in ("PATCH", "DELETE")},
    ("events-programme-admin-sponsors-list", "POST"): _g(
        _SPONSOR_CRUD, roles=_SPONSOR_DENY, tenancy=_SPONSOR_DENY, na={"closed_or_archived": _NEW_ROW}),
    ("member-guardian-consents", "POST"): _g(_CONSENT, _CONSENT, tenancy=_CONSENT, na={"roles": _MEMBER_ONLY}),
    ("member-project-pending-invite", "DELETE"): _g(_INVITE, _INVITE, tenancy=_INVITE, na={"roles": _MEMBER_ONLY}),
    ("qr-print-batch-items-bulk", "POST"): E(
        "QrPrintBatch", states={"draft": [_BULK],
                                "archived": [_F + "test_bulk_batch_items_refuse_outsiders_and_an_archived_batch"]},
        na={"printed": "Refused by the same draft-only guard the archived case drives (add_qr_to_batch)."},
        roles=[_F + "test_bulk_batch_items_refuse_outsiders_and_an_archived_batch"],
        tenancy=[_F + "test_bulk_batch_items_refuse_outsiders_and_an_archived_batch"]),
    ("request-declare-lost", "POST"): _g(
        _LOST + "test_declared_lost_closes_with_issue_and_a_lost_charge_cites_the_issue_photo",
        _LOST + "test_a_returned_loan_cannot_be_declared_lost",
        _LOST + "test_a_role_without_return_request_cannot_declare_lost",
        _LOST + "test_staff_of_another_space_get_404_and_nothing_changes"),
    ("staff-send-reminders", "POST"): _g(
        _REMIND + "test_staff_remind_three_loans_once_per_day",
        _F + "test_manual_reminders_refuse_outsiders_and_a_returned_loan",
        _F + "test_manual_reminders_refuse_outsiders_and_a_returned_loan",
        _REMIND + "test_a_foreign_loan_refuses_the_whole_call"),
    ("stocktake-cancel", "POST"): _g(
        _STOCK + "test_cancel_an_open_session_changes_no_stock",
        _F + "test_stocktake_cancel_and_line_removal_refuse_outsiders_and_a_second_cancel",
        _F + "test_stocktake_cancel_and_line_removal_refuse_outsiders_and_a_second_cancel",
        _F + "test_stocktake_cancel_and_line_removal_refuse_outsiders_and_a_second_cancel"),
    ("stocktake-count-line-delete", "DELETE"): _g(
        _STOCK + "test_remove_a_line_before_complete_but_not_after",
        _STOCK + "test_remove_a_line_before_complete_but_not_after",
        _F + "test_stocktake_cancel_and_line_removal_refuse_outsiders_and_a_second_cancel",
        _F + "test_stocktake_cancel_and_line_removal_refuse_outsiders_and_a_second_cancel"),
    **{(f"platform-tenant-report-{kind}", "POST"): _g(_PTR, _PTR, _PTR, _PTR) for kind in ("job", "ticket", "download")},
    ("report-export-job", "POST"): _g(
        _REPORT, _REPORT, _ROLE_CENSUS, _F + "test_queueing_a_report_export_is_concealed_from_another_space"),
    ("report-export-job-ticket", "POST"): _g(_TICKET, _TICKET, _ROLE_CENSUS, _TENANT_CENSUS),
    ("report-export-job-download", "POST"): _g(_TICKET, _TICKET, _ROLE_CENSUS, _TENANT_CENSUS),
    ("report-export-job-aggregate", "POST"): _g(_AGG, _AGG, _AGG, na={"tenancy": _AGGREGATE}),
    ("report-export-job-ticket-aggregate", "POST"): _g(_TICKET, _TICKET, _AGG, na={"tenancy": _AGGREGATE}),
    ("report-export-job-download-aggregate", "POST"): _g(_TICKET, _AGG, _AGG, na={"tenancy": _AGGREGATE}),
    ("admin-event-registration-requote", "POST"): _g(
        "tests/events/test_b14_r2_quote_currency.py::test_a_waiting_quote_in_the_old_currency_is_not_charged_until_quoted_again",
        _F + "test_requoting_a_registration_is_refused_to_outsiders_and_when_cancelled",
        _F + "test_requoting_a_registration_is_refused_to_outsiders_and_when_cancelled",
        _F + "test_requoting_a_registration_is_refused_to_outsiders_and_when_cancelled"),
    ("member-event-registration-answers", "PATCH"): _g(
        _ANSWERS, _ANSWERS, tenancy=_ANSWERS, na={"roles": _MEMBER_ONLY}),
    ("auth-security-alerts-sign-in", "POST"): _g(
        _F + "test_a_security_sign_in_link_starts_one_session_only",
        _F + "test_a_security_sign_in_link_starts_one_session_only",
        na={"roles": _PUBLIC, "tenancy": _PUBLIC}),
    ("auth-walk-in-contact-confirm", "POST"): _g(
        "tests/accounts/test_walk_in_contact_f1.py::test_a_walk_in_confirms_once_and_loan_mail_then_reaches_that_address_only",
        "tests/accounts/test_walk_in_contact_f1.py::test_a_walk_in_confirms_once_and_loan_mail_then_reaches_that_address_only",
        na={"roles": _PUBLIC, "tenancy": _PUBLIC}),
    ("command", "audit_action_reference"): _cmd(
        "tests/test_audit_action_reference_doc.py::test_the_committed_reference_is_exactly_what_the_catalogue_renders",
        _CMD + "test_the_audit_action_reference_renders_the_same_twice"),
    ("command", "erase_purged_card_details"): _cmd(
        "tests/card_designs/test_card_erasure_backfill.py::test_the_upgrade_step_erases_once_and_reports_counts_only",
        "tests/card_designs/test_card_erasure_backfill.py::test_the_upgrade_step_erases_once_and_reports_counts_only"),
    ("command", "finish_card_reasons"): _cmd(
        "tests/makerspaces/test_member_card_revoke_reason_b21.py::test_the_command_finishes_the_kept_reasons",
        "tests/makerspaces/test_member_card_revoke_reason_b21.py::test_the_command_finds_nothing_to_do_the_second_time"),
    ("command", "rewrap_pii_keys"): _cmd(
        "tests/encryption/test_rewrap_pii_keys_b22.py::test_dry_run_changes_nothing_then_the_run_moves_every_key_and_a_rerun_is_a_no_op",
        "tests/encryption/test_rewrap_pii_keys_b22.py::test_dry_run_changes_nothing_then_the_run_moves_every_key_and_a_rerun_is_a_no_op"),
    ("command", "sweep_tenant_dump_scratch"): _cmd(
        _CMD + "test_a_second_scratch_sweep_finds_nothing_left", _CMD + "test_a_second_scratch_sweep_finds_nothing_left"),
    ("command", "tenant_route_coverage"): _cmd(
        "tests/fork_parity/test_lim_b_tenant_route_coverage.py::test_coverage_command_and_system_check_derive_exact_methods",
        _CMD + "test_the_route_coverage_report_is_the_same_twice"),
}
