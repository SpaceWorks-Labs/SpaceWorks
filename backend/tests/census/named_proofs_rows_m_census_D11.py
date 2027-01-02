"""D11 proofs registered by M: sixteen action and device writes whose tests existed but were never named here.

Each row names a success with its effect and audit row, then the state, role and object refusals.
`admin-maintenance-schedule-deactivate` has no row: another D11 case already covers it.
"""
_AUDIT = "tests/flows/test_write_audit_rows_d11m.py::"
_MACH_ROLES = "tests/flows/test_sweep_roles_mach.py::test_anonymous_and_a_plain_member_are_denied_on_every_staff_route"
_DEVICE_ANON = "tests/flows/test_sweep_roles_mach.py::test_anonymous_is_denied_on_every_member_side_route"
_MACH_OBJECT = ("tests/flows/test_sweep_tenancy_machines_gmach.py::"
                "test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route")
_SIGNED_A = ("tests/devices/test_signed_identity_a_cx9_wp2r3b.py::"
             "test_each_signed_operation_refuses_invalid_identity_without_any_nonce_or_domain_change")
_SIGNED_B = _SIGNED_A.replace("identity_a_", "identity_b_")
_EVENT_OBJ = "tests/flows/test_sweep_events_obj_evtgb.py::"
_EVENT_SWEEP = "tests/flows/test_sweep_events.py::"
_STATION = "tests/events/test_event_checkin_station.py::"
_ACCESS = "tests/parity_0120/machine_access/"
_DEV_SIGNED = "tests/flows/test_sweep_tenancy_devsig_gm2x.py::"
_DEV_STAFF = "tests/flows/test_sweep_tenancy_devstaff_gm2x.py::"
_MINORS = "tests/makerspaces/test_flow_member_minors_http_gmem3.py::"
_MEMBER_ROLES = "tests/flows/test_role_sweep_gmem.py::"
_ANON = _MEMBER_ROLES + "test_anonymous_gets_the_exact_challenge_on_every_authenticated_route"
_VOUCH = "tests/makerspaces/test_membership_admission_review.py::"
_CELLS = "tests/devices/test_adapter_cells_mfin.py::"

PROOFS = {
    ("admin-event-registration-approve", "POST"): (
        ("tests/events/test_registration_policy.py::test_approval_endpoints_are_scoped_and_documented",),
        ("tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status",
         _EVENT_OBJ + "test_roles_obj", _EVENT_OBJ + "test_tenancy_obj_foreign_id_equals_missing_id")),
    ("admin-event-check-in-station-rotate", "POST"): (
        ("tests/events/test_checkin_states_evc.py::test_the_station_pin_rotates_in_every_event_state",),
        (_STATION + "test_station_controls_are_feature_gated_on_both_sides",
         _EVENT_SWEEP + "test_roles_sweep_staff_route",
         _EVENT_SWEEP + "test_tenancy_sweep_foreign_id_equals_missing_id")),
    ("admin-issue-start", "POST"): (
        (_AUDIT + "test_issue_start_moves_the_issue_and_audits_once",),
        ("tests/maintenance/test_issue_closed_states_gmach3.py::"
         "test_a_closed_issue_refuses_the_action_with_the_typed_409_and_changes_nothing",
         "tests/admin_api/test_defects_593_d07.py::test_repair_step_routes_and_work_orders_follow_593", _MACH_ROLES)),
    ("admin-machine-access-revoke", "POST"): (
        (_ACCESS + "test_api.py::test_space_manager_grants_lists_and_revokes_over_http",),
        (_ACCESS + "test_api.py::test_cross_tenant_is_a_404_and_a_member_is_refused",
         _ACCESS + "test_space_scoping_336k.py::"
         "test_revoking_a_grant_outside_the_machine_scope_is_a_404_and_changes_nothing", _MACH_ROLES)),
    ("admin-machine-job-queue-now", "POST"): (
        (_AUDIT + "test_queue_now_queues_a_free_approved_job_and_audits_the_staff_member",),
        (_AUDIT + "test_queue_now_leaves_an_unpaid_job_waiting_and_refuses_staff_elsewhere",
         "tests/flows/test_fix_w7_mach.py::test_queue_now_refuses_a_job_in_a_terminal_status",
         _MACH_ROLES, _MACH_OBJECT)),
    ("admin-machine-service-request-reprint", "POST"): (
        ("tests/machines/test_reprint_quota_creators_cx7.py::"
         "test_reprint_http_max_then_max_plus_one_has_exact_error_and_no_child",),
        ("tests/flows/test_sweep_states_machines_gmach.py::"
         "test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome", _MACH_ROLES, _MACH_OBJECT)),
    ("admin-minor-clear", "POST"): (
        (_MINORS + "test_clearing_a_minor_is_200_once_and_a_second_clear_is_idempotent_with_one_audit_row",),
        (_MINORS + "test_a_missing_profile_and_a_profile_of_another_space_answer_the_same_404_on_clear_and_consent",
         "tests/admin_api/test_member_scope_b15.py::test_minors_and_consents_are_limited_to_the_leads_unit",
         _MEMBER_ROLES + "test_a_plain_member_is_refused_before_the_body_is_read_on_every_staff_route")),
    ("admin-membership-term-cancel", "POST"): (
        ("tests/makerspaces/test_membership_plan_remaining.py::test_plan_create_patch_and_term_cancel_record_audits",),
        ("tests/makerspaces/test_membership_plans.py::test_staff_plan_and_term_api_is_scoped_and_module_gated",
         "tests/admin_api/test_membership_refusal_d07r11.py::test_standing_staff_without_manage_members_gets_403")),
    ("devices:admin-printer-job-apply", "POST"): (
        (_AUDIT + "test_printer_job_apply_over_http_applies_a_reviewed_report_once",),
        ("tests/devices/test_printer_boundaries.py::"
         "test_staff_approval_rechecks_machine_scope_and_device_kind_is_checked_per_report",
         "tests/devices/test_unit_scope_jobs.py::test_dispatch_lists_detail_and_apply_stop_at_the_unit",
         _DEV_STAFF + "test_printer_staff_routes_conceal_a_foreign_space", _MACH_ROLES)),
    ("devices:device-adapter-artifact-complete", "POST"): (
        ("tests/devices/test_artifact_complete_cell_mfin.py::"
         "test_artifact_complete_promotes_a_real_pending_artifact_once_and_a_repeat_is_idempotent",),
        (_DEV_SIGNED + "test_a_foreign_credential_cannot_address_a_home_object_by_id", _SIGNED_A, _DEVICE_ANON)),
    ("devices:device-adapter-command-lease", "POST"): (
        (_CELLS + "test_command_lease_hands_over_one_command_and_ack_closes_it_once",),
        (_DEV_SIGNED + "test_a_foreign_credential_never_leases_a_home_command", _SIGNED_A, _DEVICE_ANON)),
    ("devices:device-adapter-job-lease", "POST"): (
        (_CELLS + "test_job_lease_ack_and_progress_walk_a_dispatched_job",),
        ("tests/devices/test_tenancy_cells_mfin.py::test_job_lease_never_hands_a_foreign_adapter_the_home_job",
         "tests/parity_0120/adapter_api/test_job_dispatch.py::"
         "test_the_area_clear_gate_holds_the_lease_until_the_area_is_confirmed", _SIGNED_A, _DEVICE_ANON)),
    ("devices:device-command-lease", "POST"): (
        (_DEV_STAFF + "test_a_foreign_printer_credential_never_leases_a_home_command",),
        ("tests/devices/test_printer_jobs.py::"
         "test_adapter_module_off_is_400_and_source_gate_refuses_delivery_and_results", _SIGNED_B, _DEVICE_ANON)),
    ("member-admission-vouch", "POST"): (
        (_VOUCH + "test_vouch_http_scopes_local_member_and_refuses_foreign_or_revoked_member",),
        (_VOUCH + "test_vouch_with_a_body_of_the_wrong_type_is_a_400_and_records_nothing", _ANON)),
    ("member-waiver-accept", "POST"): (
        ("tests/makerspaces/test_membership_waiver_remaining.py::"
         "test_publish_supersedes_once_duplicate_version_refuses_and_acceptance_audits_current_version",),
        ("tests/accounts/test_claim_session_contract_p7.py::test_claim_session_cannot_accept_a_waiver", _ANON)),
    ("member-ticket-transfer-accept", "POST"): (
        ("tests/events/test_member_tickets_ef2.py::"
         "test_a_transfer_link_answers_an_unknown_or_used_token_alike_and_takes_the_right_holder",),
        ("tests/events/test_closed_event_orders_evtgd.py::"
         "test_transfer_claim_and_member_cancel_are_refused_on_a_closed_event",
         _EVENT_SWEEP + "test_roles_sweep_member_or_public_route")),
}
