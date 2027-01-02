"""Edit-flow registry for the `events` module (part 6/6) (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

_SR = "tests/flows/test_sweep_events.py::test_roles_sweep_%s[%s]"  # EVT-GAP-A sweep (decisions 1094, 1150)
_ST = "tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[%s]"

EDIT_FLOW_MATRIX = {
    ("member-event-feedback", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-event-feedback-POST")],
    ),
    ("member-event-order-quote", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-event-order-quote-POST")],
    ),
    ("member-event-orders", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_paid_order_paused_settlement_r23_cx11a.py::test_one_item_recovery_page_drains_older_suspended_paid_order_then_active_work", "tests/events/test_paid_order_paused_settlement_r23_cx11a.py::test_real_paid_order_settles_suspended_without_inherited_permit", "tests/events/test_paid_order_paused_settlement_r23_cx11a.py::test_settlement_permit_preserves_suspended_tenant_source_freeze"]},
        roles=["tests/shop/test_shop_notices_conditions_246.py::test_a_queued_notice_is_stale_once_the_shop_module_is_off_or_the_role_is_lost"],
        tenancy=["tests/events/test_paid_order_paused_settlement_r23_cx11a.py::test_settlement_permit_preserves_suspended_tenant_source_freeze", "tests/shop/test_shop_notices_conditions_246.py::test_staff_notice_reaches_shop_authority_only_and_never_another_space"],
    ),
    ("member-event-registration-cancel", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-event-registration-cancel-POST")],
        states={"live": ["tests/events/test_account_ticket_access.py::test_account_ticket_ownership_survives_audience_edits_without_opening_member_history"], "closed_or_archived": ["tests/events/test_organization_audience_projections.py::test_own_ticket_png_qr_calendar_and_cancel_survive_membership_and_organizer_loss"]},
    ),
    ("member-event-speaker-claim", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-event-speaker-claim-POST")],
        states={"live": ["tests/p2_events/test_speakers.py::test_api_routes_list_search_assign_invite_remove_and_claim"]},
    ),
    ("member-event-stage-draft", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-event-stage-draft-POST")],
    ),
    ("member-event-stage-file-complete", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-event-stage-file-complete-POST")],
    ),
    ("member-event-stage-file-create", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-event-stage-file-create-POST")],
    ),
    ("member-event-stage-file-detail", "DELETE"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-event-stage-file-detail-DELETE")],
    ),
    ("member-event-stage-response", "PUT"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-event-stage-response-PUT")],
    ),
    ("member-event-stage-response-submit", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-event-stage-response-submit-POST")],
    ),
    ("member-order-attendees", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-order-attendees-POST")],
        states={"live": ["tests/events/test_orders.py::test_buyer_assigns_and_chases_attendees", "tests/events/test_runtime_r26_http_cx11a.py::test_private_order_projection_succeeds_after_its_committed_write"]},
    ),
    ("member-order-cancel", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-order-cancel-POST")],
        states={"live": ["tests/events/test_checkout_holds.py::test_buyer_abandons_an_unpaid_order"]},
    ),
    ("member-order-chase", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-order-chase-POST")],
        states={"live": ["tests/events/test_runtime_r26_http_cx11a.py::test_private_order_projection_succeeds_after_its_committed_write"]},
    ),
    ("member-order-seat-claim", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-order-seat-claim-POST")],
    ),
    ("member-personal-calendar-feed", "DELETE"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-personal-calendar-feed-DELETE")],
        states={"live": ["tests/l18_local/test_calendar_feeds.py::test_shift_feed_has_only_my_approved_shifts_and_rotation_revocation_and_switch_kill_links"]},
    ),
    ("member-personal-calendar-feed", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/accounts/test_walk_in_claim_gaps.py::test_a_claim_code_is_never_issued_for_a_revoked_membership", "tests/accounts/test_walk_in_claim_gaps.py::test_a_code_issued_before_the_membership_was_revoked_cannot_be_redeemed"], "live": ["tests/accounts/test_walk_in_claim_gaps.py::test_a_code_redeemed_at_another_makerspace_is_refused", "tests/accounts/test_walk_in_claim_gaps.py::test_wrong_codes_over_http_accumulate_and_lock_the_code_out", "tests/events/test_calendar_feed_switch_cx2.py::test_personal_calendar_switch_refuses_without_changing_the_issued_token"]},
        roles=["tests/accounts/test_walk_in_claim_gaps.py::test_a_code_issued_before_the_membership_was_revoked_cannot_be_redeemed", "tests/events/test_fix_events_3_r2.py::test_a_non_member_cannot_create_a_personal_calendar_feed_in_a_space"],
        tenancy=["tests/accounts/test_walk_in_claim_gaps.py::test_a_code_redeemed_at_another_makerspace_is_refused", "tests/p3_wire/test_booking_issue_count.py::test_open_booking_issues_counts_only_this_tenants_unresolved_issues"],
    ),
    ("member-series-passes", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-series-passes-POST")],
        states={"live": ["tests/events/test_l6_pass_probe.py::test_probe"], "closed_or_archived": ["tests/events/test_series_passes.py::test_pass_covers_occurrences_and_cancel_opens_partial_due"]},
    ),
    ("member-ticket-change-type", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_ticket_change_rounding_r34_cx11a.py::test_ticket_change_rounding_boundary_keeps_identity_debt_snapshot_and_exact_audits", "tests/events/test_ticket_type_standing_r5_cx11a.py::test_type_change_resolves_owner_before_events_gate_and_restores_same_ticket", "tests/events/test_type_change.py::test_cheaper_type_switches_now_and_opens_refund_case"]},
        roles=["tests/events/test_type_change.py::test_type_change_refused_when_not_allowed"],
    ),
    ("member-ticket-claim", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/backup/test_offsite_jobs.py::test_expired_upload_claim_is_retried_and_previous_holder_cannot_commit", "tests/evidence/test_reservation_cleanup_leases_cx7_r1.py::test_expired_promotion_is_fenced_even_if_the_old_worker_completes_late", "tests/managed_hosting/test_fix955_marker_ttl.py::test_an_expired_marker_is_taken_over_and_a_live_one_refuses"], "live": ["tests/card_designs/test_cutout_worker_switch_cx11a.py::test_queued_cutout_skips_off_without_attempt_or_audit_and_resumes_same_job", "tests/census/test_completion_backup_flow_D06.py::test_offsite_worker_preserves_source_and_retry_intent", "tests/census/test_connections_census_D13_r8_schedules.py::test_schedule_claim_reads_the_reports_capability_both_ways"]},
        roles=["tests/backup/test_offsite_jobs.py::test_expired_upload_claim_is_retried_and_previous_holder_cannot_commit", "tests/census/test_connections_census_D13_r8_schedules.py::test_schedule_claim_reads_the_reports_capability_both_ways", "tests/events/test_orders.py::test_unverified_email_cannot_claim"],
        tenancy=["tests/l5_local/test_offline_claims.py::test_claims_are_off_by_default_and_404"],
    ),
    ("member-ticket-transfer", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_ticketing_switch_policies_cx11a.py::test_ticket_transfer_switch_off_refuses_before_dml_and_restores_same_ticket", "tests/events/test_transfers.py::test_accepted_transfer_moves_registration_and_rotates_token", "tests/events/test_transfers.py::test_transfer_needs_the_organiser_switch"]},
        roles=["tests/shop/test_event_offers.py::test_offers_are_scoped_to_the_space_and_the_shop_roles"],
    ),
    ("member-ticket-transfer", "DELETE"): E(
        "generic",
        states={"live": ["tests/events/test_transfer_cancel_screens05r2.py::test_a_cancelled_offer_cannot_be_accepted_and_says_so"],
                "closed_or_archived": ["tests/events/test_transfer_cancel_screens05r2.py::test_cancelling_still_works_when_transfers_were_switched_off"]},
        roles=["tests/events/test_transfer_cancel_screens05r2.py::test_only_the_holder_cancels"],
        tenancy=["tests/events/test_transfer_cancel_screens05r2.py::test_only_the_holder_cancels"],
    ),
    ("member-ticket-transfer-accept", "POST"): E(
        "generic", roles=[_SR % ("member_or_public_route", "member-ticket-transfer-accept-POST")],
        states={"live": ["tests/events/test_transfer_admission_r29_cx11a.py::test_recipient_prerequisite_changed_at_command_entry_precedes_transfer_gate_and_preparation", "tests/events/test_transfer_admission_r29_cx11a.py::test_unknown_transfer_bearer_keeps_its_exact_refusal_in_every_switch_state", "tests/events/test_transfer_preparation_r18_cx11a.py::test_transfer_acceptance_prerequisite_precedes_all_preparation"]},
    ),
    ("public-event-feedback", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_lane_e_certificate_renderability.py::test_feedback_overflow_rolls_back_response_and_succeeds_after_design_correction", "tests/l2_local/test_anonymous_feedback.py::test_switch_off_closes_an_anonymous_form_instead_of_identifying_people"]},
        roles=["tests/l2_local/test_anonymous_feedback.py::test_switch_off_closes_an_anonymous_form_instead_of_identifying_people"],
    ),
    ("public-event-register", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_claim_acceptance_p7.py::test_claim_reads_public_events_and_registers_as_the_member", "tests/accounts/test_member_registration_m1.py::test_duplicate_and_weak_signup_behavior", "tests/accounts/test_member_registration_m1.py::test_managed_otp_quota_and_response_leak_sweep"], "closed_or_archived": ["tests/events/test_member_cancellation_policy.py::test_cancellation_throttle_is_per_member_and_does_not_spend_create_budget", "tests/events/test_member_cancellation_policy.py::test_cancelled_paid_registration_cannot_revive_or_reuse_terminal_charge", "tests/events/test_organization_audience_projections.py::test_own_ticket_png_qr_calendar_and_cancel_survive_membership_and_organizer_loss"]},
        roles=["tests/events/test_member_cancellation_policy.py::test_cancelled_paid_registration_cannot_revive_or_reuse_terminal_charge", "tests/events/test_organization_audience_admission.py::test_optional_invites_cannot_substitute_for_membership_or_consume_on_failed_admission", "tests/events/test_organization_audience_predicate.py::test_service_flags_and_superadmin_cannot_bypass"],
        tenancy=["tests/accounts/test_member_registration_m1.py::test_managed_otp_quota_and_response_leak_sweep", "tests/events/test_event_checkin_member_p14.py::test_neither_the_honeypot_nor_the_duplicate_branch_leaks_a_token", "tests/events/test_event_invites.py::test_bad_invites_have_uniform_404_and_do_not_register"],
    ),
    ("public-event-ticket-shop", "POST"): E(
        "generic",
    ),
}


# EVT-GAP-D promotion of the states cells (decisions 1150, 1169, 1172).
from .evt_events_gap_d import apply as _apply_gap_d  # noqa: E402

_apply_gap_d(EDIT_FLOW_MATRIX)


# EVT-ROLES promotion of the roles and tenancy cells (decisions 733, 1150, 1168, 1169).
from .evtr_evidence import apply as _apply_evtr  # noqa: E402

_apply_evtr(EDIT_FLOW_MATRIX)

# EVT-FINISH promotion (decisions 1224, 1228).
from .evtfin_evidence import apply as _apply_evtfin  # noqa: E402

_apply_evtfin(EDIT_FLOW_MATRIX)
