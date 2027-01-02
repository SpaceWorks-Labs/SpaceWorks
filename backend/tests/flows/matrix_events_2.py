"""Edit--flow registry for the `events` module (part 2/6) (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

_SR = "tests/flows/test_sweep_events.py::test_roles_sweep_%s[%s]"  # EVT-GAP-A sweep (decisions 1094, 1150)
_ST = "tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[%s]"

EDIT_FLOW_MATRIX = {
    ("admin-event-order-seat-give-back", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_paid_place_money_back.py::test_staff_give_back_only_the_empty_place"],
                "closed_or_archived": ["tests/events/test_paid_place_money_back.py::test_a_place_of_an_event_that_is_over_can_still_be_given_back"]},
        roles=["tests/events/test_paid_place_money_back.py::test_only_the_event_team_may_give_a_place_back"],
        tenancy=["tests/events/test_paid_place_money_back.py::test_event_staff_of_another_space_get_the_answer_for_a_missing_order"],
    ),
    ("admin-event-publish", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_admin_api.py::test_all_mutations_emit_audit_rows', 'tests/events/test_admin_api.py::test_lifecycle_errors_are_typed_and_service_failures_do_not_persist', 'tests/events/test_admin_api.py::test_managers_and_visible_superadmins_succeed', 'tests/events/test_states_lifecycle_evtgb.py::test_event_lifecycle_action_in_every_state'], 'closed_or_archived': ['tests/events/test_states_lifecycle_evtgb.py::test_event_lifecycle_action_in_every_state']},
        roles=['tests/events/test_wp3_registration_lifecycle_cx9.py::test_c1_c6_publish_is_once_only_with_one_audit_and_forbidden_transition_is_typed', 'tests/events/test_wp3_registration_lifecycle_cx9.py::test_c7_underprivileged_staff_cannot_publish_and_nothing_changes'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-publish-POST]'],
    ),
    ("admin-event-refund-policy", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_refund_override.py::test_organiser_without_manage_events_cannot_override', 'tests/events/test_refund_override.py::test_override_applies_and_locks_after_first_sale', 'tests/modules/test_registry_conditions_246.py::test_capability_is_off_when_a_required_feature_is_off', 'tests/events/test_states_money_evtgb.py::test_refund_policy_override_in_every_event_state'], 'closed_or_archived': ['tests/events/test_states_money_evtgb.py::test_refund_policy_override_in_every_event_state']},
        roles=['tests/events/test_refund_override.py::test_organiser_without_manage_events_cannot_override', 'tests/modules/test_registry_conditions_246.py::test_capability_is_off_when_a_required_feature_is_off', 'tests/modules/test_registry_conditions_246.py::test_capability_is_off_when_its_parent_module_is_removed'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-refund-policy-POST]'],
    ),
    ("admin-event-registration-answers", "PATCH"): E(
        'generic',
        states={'live': ['tests/census/test_registration_answers_census_D02.py::test_answer_edit_retry_and_changed_edit_under_one_operation_id', 'tests/events/test_lane_b_staff_api.py::test_answer_edit_does_not_accept_other_event_grants', 'tests/events/test_lane_b_staff_api.py::test_answer_edit_rejects_status_reassignment_and_registration_creation_fields']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-registration-answers]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-registration-answers]'],
    ),
    ("admin-event-registration-approve", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_bulk_registration_preparation.py::test_bulk_locks_later_event_before_overlapping_single_decision', 'tests/events/test_event_organizers.py::test_unlinked_organizer_can_manage_only_its_exact_event', 'tests/events/test_registration_policy.py::test_approval_endpoints_are_scoped_and_documented', 'tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status'], 'closed_or_archived': ['tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status', 'tests/events/test_registration_policy.py::test_approval_endpoints_are_scoped_and_documented']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-registration-approve]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-registration-approve]'],
    ),
    ("admin-event-registration-cancel", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status'], 'closed_or_archived': ['tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-registration-cancel]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-registration-cancel]'],
    ),
    ("admin-event-registration-collect-payment", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_collect_at_desk.py::test_desk_collect_switch_off', 'tests/events/test_collect_at_desk.py::test_desk_records_a_cash_receipt', 'tests/events/test_collect_at_desk.py::test_desk_terminal_rail_conflict_is_a_typed_409', 'tests/events/test_states_registration_evtgb.py::test_money_actions_refuse_a_free_ticket_in_every_status'], 'closed_or_archived': ['tests/test_r1_authz_races.py::test_collect_refuses_when_membership_is_revoked_after_lookup', 'tests/events/test_collect_at_desk.py::test_desk_records_a_cash_receipt', 'tests/events/test_states_registration_evtgb.py::test_money_actions_refuse_a_free_ticket_in_every_status']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-registration-collect-payment]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-registration-collect-payment]'],
    ),
    ("admin-event-registration-correct-attendance", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status'], 'closed_or_archived': ['tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-registration-correct-attendance]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-registration-correct-attendance]'],
    ),
    ("admin-event-registration-list", "POST"): E(
        "generic", tenancy=[_ST % "admin-event-registration-list-POST"],
        states={"live": ["tests/census/test_staff_registration_census_D02.py::test_staff_registration_retry_and_other_member_under_one_operation_id", "tests/events/test_invite_consumption_actor.py::test_invite_consumption_uses_initiating_actor", "tests/events/test_registration_audience.py::test_staff_can_register_a_returning_attendee_without_inventing_a_membership"]},
        roles=["tests/test_module_program_security_p11.py::test_a_restricted_member_cannot_be_registered_for_an_event"],
    ),
    ("admin-event-registration-mark-attended", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_admin_api.py::test_all_mutations_emit_audit_rows', 'tests/events/test_admin_api.py::test_fifo_pagination_and_attendance_response', 'tests/events/test_admin_api.py::test_managers_and_visible_superadmins_succeed', 'tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status'], 'closed_or_archived': ['tests/events/test_event_checkin_resolve_p14.py::test_a_cancelled_registration_cannot_be_confirmed', 'tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-registration-mark-attended]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-registration-mark-attended]'],
    ),
    ("admin-event-registration-pay-link", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_collect_at_desk.py::test_add_guest_pay_link', 'tests/events/test_states_registration_evtgb.py::test_money_actions_refuse_a_free_ticket_in_every_status'], 'closed_or_archived': ['tests/events/test_collect_at_desk.py::test_add_guest_pay_link', 'tests/events/test_states_registration_evtgb.py::test_money_actions_refuse_a_free_ticket_in_every_status']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-registration-pay-link]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-registration-pay-link]'],
    ),
    ("admin-event-registration-promote", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status'], 'closed_or_archived': ['tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-registration-promote]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-registration-promote]'],
    ),
    ("admin-event-registration-reject", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_registration_policy.py::test_approval_endpoints_are_scoped_and_documented', 'tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status'], 'closed_or_archived': ['tests/events/test_states_registration_evtgb.py::test_transition_action_in_every_registration_status']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-registration-reject]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-registration-reject]'],
    ),
    ("admin-event-registration-restore", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_lane_b_restore.py::test_http_restore_requires_manage_registrations_and_returns_provenance', 'tests/events/test_states_registration_evtgb.py::test_restore_refuses_every_status_and_a_member_less_cancellation', 'tests/events/test_lane_b_restore.py::test_restore_preserves_identity_exact_state_and_emits_lifecycle'], 'closed_or_archived': ['tests/events/test_states_registration_evtgb.py::test_restore_refuses_every_status_and_a_member_less_cancellation']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-registration-restore]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-registration-restore]'],
    ),
    ("admin-event-report-switches", "PATCH"): E(
        'generic',
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-report-switches-PATCH]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-report-switches-PATCH]'],
        na={'live': 'a makerspace-level setting: there is no event or series in the path, so there is no object state to vary (its module and feature switches are covered by the switch matrix)', 'closed_or_archived': 'a makerspace-level setting: there is no event or series in the path, so there is no object state to vary (its module and feature switches are covered by the switch matrix)'},
    ),
    ("admin-event-sales-settings", "PUT"): E(
        'generic',
        states={'live': ['tests/events/test_states_money_evtgb.py::test_sales_settings_put_in_every_event_state', 'tests/events/test_ticketing_staff_routes_mod2.py::test_sales_settings_get_defaults_put_saves_and_audits_the_sorted_field_names'], 'closed_or_archived': ['tests/events/test_states_money_evtgb.py::test_sales_settings_put_in_every_event_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-sales-settings-PUT]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-sales-settings-PUT]'],
    ),
    ("admin-event-series-cancel", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_states_lifecycle_evtgb.py::test_series_lifecycle_action_in_every_state'], 'closed_or_archived': ['tests/events/test_states_lifecycle_evtgb.py::test_series_lifecycle_action_in_every_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-series-cancel-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-series-cancel-POST]'],
    ),
    ("admin-event-series-collaboration-remove", "POST"): E(
        "generic",
    ),
    ("admin-event-series-collaboration-respond", "POST"): E(
        "generic",
    ),
    ("admin-event-series-collaborators", "PUT"): E(
        "generic", roles=[_SR % ("staff_route" if True else "member_or_public_route", "admin-event-series-collaborators-PUT")], tenancy=[_ST % "admin-event-series-collaborators-PUT"],
    ),
    ("admin-event-series-complete", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_states_lifecycle_evtgb.py::test_series_lifecycle_action_in_every_state'], 'closed_or_archived': ['tests/events/test_states_lifecycle_evtgb.py::test_series_lifecycle_action_in_every_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-series-complete-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-series-complete-POST]'],
    ),
    ("admin-event-series-extend", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_states_lifecycle_evtgb.py::test_series_extend_in_every_state'], 'closed_or_archived': ['tests/events/test_states_lifecycle_evtgb.py::test_series_extend_in_every_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-series-extend-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-series-extend-POST]'],
    ),
    ("admin-event-series-image", "DELETE"): E(
        "generic", roles=[_SR % ("staff_route" if True else "member_or_public_route", "admin-event-series-image-DELETE")], tenancy=[_ST % "admin-event-series-image-DELETE"],
    ),
    ("admin-event-series-image", "POST"): E(
        "generic", roles=[_SR % ("staff_route" if True else "member_or_public_route", "admin-event-series-image-POST")], tenancy=[_ST % "admin-event-series-image-POST"],
    ),
    ("admin-event-series-image", "PUT"): E(
        "generic", roles=[_SR % ("staff_route" if True else "member_or_public_route", "admin-event-series-image-PUT")], tenancy=[_ST % "admin-event-series-image-PUT"],
    ),
    ("admin-event-series-invite-revoke", "POST"): E(
        'generic',
        states={'live': ['tests/parity_0120/e_b5/test_series_invites.py::test_routes_add_list_and_revoke_with_cross_tenant_404', 'tests/events/test_states_access_evtgb.py::test_series_allowlist_add_skip_duplicate_and_revoke_in_every_series_state'], 'closed_or_archived': ['tests/events/test_states_access_evtgb.py::test_series_allowlist_add_skip_duplicate_and_revoke_in_every_series_state']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-series-invite-revoke]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-series-invite-revoke]'],
    ),
    ("admin-event-series-invites", "POST"): E(
        'generic',
        states={'live': ['tests/parity_0120/e_b5/test_series_invites.py::test_routes_add_list_and_revoke_with_cross_tenant_404', 'tests/events/test_states_access_evtgb.py::test_series_allowlist_add_skip_duplicate_and_revoke_in_every_series_state'], 'closed_or_archived': ['tests/events/test_states_access_evtgb.py::test_series_allowlist_add_skip_duplicate_and_revoke_in_every_series_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-series-invites-POST]'],
        tenancy=['tests/parity_0120/e_b5/test_series_invites.py::test_routes_add_list_and_revoke_with_cross_tenant_404'],
    ),
    ("admin-event-series-list-create", "POST"): E(
        'generic',
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-series-list-create-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-series-list-create-POST]'],
        na={'live': 'a create route: the new object has no prior state (the makerspace is only its container), so no live or closed variant of it exists', 'closed_or_archived': 'a create route: the new object has no prior state (the makerspace is only its container), so no live or closed variant of it exists'},
    ),
    ("admin-event-series-pass-types", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_states_money_evtgb.py::test_series_pass_type_create_and_patch_in_every_series_state'], 'closed_or_archived': ['tests/events/test_states_money_evtgb.py::test_series_pass_type_create_and_patch_in_every_series_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-series-pass-types-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-series-pass-types-POST]'],
    ),
    ("admin-event-series-publish", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_states_lifecycle_evtgb.py::test_series_lifecycle_action_in_every_state'], 'closed_or_archived': ['tests/events/test_states_lifecycle_evtgb.py::test_series_lifecycle_action_in_every_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-series-publish-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-series-publish-POST]'],
    ),
    ("admin-event-short-link", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_states_access_evtgb.py::test_short_link_create_is_idempotent_and_regenerate_retires_the_old_code'], 'closed_or_archived': ['tests/events/test_states_access_evtgb.py::test_short_link_is_refused_for_every_event_that_is_not_published']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-short-link-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-short-link-POST]'],
    ),
    ("admin-event-short-link-regenerate", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_states_access_evtgb.py::test_short_link_create_is_idempotent_and_regenerate_retires_the_old_code'], 'closed_or_archived': ['tests/events/test_states_access_evtgb.py::test_short_link_is_refused_for_every_event_that_is_not_published']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-short-link-regenerate-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-short-link-regenerate-POST]'],
    ),
    ("admin-event-speaker-invite", "POST"): E(
        'generic',
        states={'live': ['tests/p2_events/test_speakers.py::test_api_routes_list_search_assign_invite_remove_and_claim', 'tests/events/test_states_access_evtgb.py::test_speaker_invite_then_remove_twice_in_every_event_state'], 'closed_or_archived': ['tests/events/test_states_access_evtgb.py::test_speaker_invite_then_remove_twice_in_every_event_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-speaker-invite-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-speaker-invite-POST]'],
    ),
    ("admin-event-speaker-remove", "POST"): E(
        'generic',
        states={'live': ['tests/p2_events/test_speakers.py::test_api_routes_list_search_assign_invite_remove_and_claim', 'tests/events/test_states_access_evtgb.py::test_speaker_invite_then_remove_twice_in_every_event_state'], 'closed_or_archived': ['tests/events/test_states_access_evtgb.py::test_speaker_invite_then_remove_twice_in_every_event_state']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-speaker-remove]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-speaker-remove]'],
    ),
    ("admin-event-speakers", "POST"): E(
        "generic", roles=[_SR % ("staff_route" if True else "member_or_public_route", "admin-event-speakers-POST")], tenancy=[_ST % "admin-event-speakers-POST"],
        states={"live": ["tests/p2_events/test_speakers.py::test_api_routes_list_search_assign_invite_remove_and_claim"]},
    ),
    ("admin-event-staff-grant-detail", "PATCH"): E(
        'generic',
        states={'live': ['tests/events/test_decision15_helper_invites_http.py::test_co_organizer_revokes_their_own_helper_over_http_but_never_a_broader_grant', 'tests/events/test_event_checkin_history.py::test_role_label_is_validated_and_patchable_over_http']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-staff-grant-detail]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-staff-grant-detail]'],
    ),
    ("admin-event-staff-grant-revoke", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_decision15_helper_invites_http.py::test_co_organizer_revokes_their_own_helper_over_http_but_never_a_broader_grant', 'tests/events/test_grant_revoke_replay_r36_cx11a.py::test_concurrent_manual_revocations_commit_one_source_change_and_one_audit', 'tests/events/test_grant_revoke_replay_r36_cx11a.py::test_repeated_manual_revocation_never_attempts_another_write_but_keeps_live_gates']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-staff-grant-revoke]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-staff-grant-revoke]'],
    ),
    ("admin-event-staff-invite-revoke", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_decision15_helper_invites_http.py::test_co_organizer_revokes_their_own_helper_over_http_but_never_a_broader_grant"]},
    ),
    ("admin-event-staff-invites", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_decision15_coorganizer_journeys.py::test_co_organizer_can_issue_a_helper_invitation_over_http", "tests/events/test_staff_grant_invites.py::test_invite_api_returns_token_once_and_lists_no_credentials"]},
    ),
    ("admin-event-stage-assignment-cancel", "POST"): E(
        "generic",
    ),
    ("admin-event-stage-assignment-extend", "POST"): E(
        "generic",
    ),
    ("admin-event-stage-assignment-reassign", "POST"): E(
        "generic",
    ),
    ("admin-event-stage-assignment-reopen", "POST"): E(
        "generic",
    ),
    ("admin-event-stage-form-activate", "POST"): E(
        "generic",
    ),
    ("admin-event-stage-form-detail", "PATCH"): E(
        "generic",
    ),
    ("admin-event-stage-form-list", "POST"): E(
        "generic",
    ),
    ("admin-event-stage-form-publish", "POST"): E(
        "generic",
    ),
    ("admin-event-stage-form-retire", "POST"): E(
        "generic",
    ),
    ("admin-event-stage-shortlist", "POST"): E(
        "generic",
    ),
    ("admin-event-tickets", "POST"): E(
        'generic',
        states={'live': ['tests/modules/test_family_events_only.py::test_events_only_create_publish_detail_register_offline_settle_checkin', 'tests/events/test_states_money_evtgb.py::test_ticket_create_in_every_event_state'], 'closed_or_archived': ['tests/events/test_states_money_evtgb.py::test_ticket_create_in_every_event_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-tickets-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-tickets-POST]'],
    ),
    ("admin-event-venue-fee", "PUT"): E(
        'generic',
        states={'live': ['tests/events/test_states_money_evtgb.py::test_venue_fee_configure_then_charge_bills_the_payer_once'], 'closed_or_archived': ['tests/events/test_states_money_evtgb.py::test_a_closed_event_still_configures_but_cannot_be_republished']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-venue-fee-PUT]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-venue-fee-PUT]'],
    ),
    ("admin-event-venue-fee-charge", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_venue_fee_room_clash_b9.py::test_charge_now_refuses_when_a_booking_appeared_after_configuring', 'tests/events/test_states_money_evtgb.py::test_venue_fee_configure_then_charge_bills_the_payer_once'], 'closed_or_archived': ['tests/events/test_states_money_evtgb.py::test_venue_fee_configure_then_charge_bills_the_payer_once', 'tests/events/test_states_money_evtgb.py::test_a_cancelled_event_never_charges_its_venue_fee']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-venue-fee-charge-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-venue-fee-charge-POST]'],
    ),
    ("admin-event-website-asset-detail", "DELETE"): E(
        "generic", roles=[_SR % ("staff_route" if True else "member_or_public_route", "admin-event-website-asset-detail-DELETE")],
    ),
    ("admin-event-website-assets", "POST"): E(
        "generic", roles=[_SR % ("staff_route" if True else "member_or_public_route", "admin-event-website-assets-POST")], tenancy=[_ST % "admin-event-website-assets-POST"],
    ),
    ("admin-event-website-content", "PUT"): E(
        "generic", roles=[_SR % ("staff_route" if True else "member_or_public_route", "admin-event-website-content-PUT")], tenancy=[_ST % "admin-event-website-content-PUT"],
    ),
    ("admin-event-website-delay", "POST"): E(
        "generic",
    ),
    ("admin-event-website-release", "POST"): E(
        "generic",
    ),
    ("admin-event-workshop-machine-link", "DELETE"): E(
        "generic", tenancy=[_ST % "admin-event-workshop-machine-link-DELETE"],
        states={"live": ["tests/events/test_event_equipment_221b.py::test_unlink_is_refused_for_staff_without_machine_authority", "tests/events/test_event_equipment_221b.py::test_unlink_keeps_the_row_and_booking_and_allows_relinking"]},
    ),
    ("admin-event-workshop-machine-replacement", "POST"): E(
        "generic", tenancy=[_ST % "admin-event-workshop-machine-replacement-POST"],
        states={"closed_or_archived": ["tests/events/test_event_workshop_machines.py::test_cancelled_machine_booking_is_replaced_and_the_link_keeps_the_original"]},
    ),
    ("admin-event-workshop-machines", "POST"): E(
        "generic", tenancy=[_ST % "admin-event-workshop-machines-POST"],
    ),
    ("admin-machine-use-event", "PUT"): E(
        "generic", tenancy=[_ST % "admin-machine-use-event-PUT"],
        states={"live": ["tests/events/test_machine_use_342.py::test_api_member_picker_lists_only_my_events_and_staff_route_sets_the_link"]},
    ),
    ("admin-request-event-context", "DELETE"): E(
        "generic", tenancy=[_ST % "admin-request-event-context-DELETE"],
    ),
    ("admin-request-event-context", "PUT"): E(
        "generic", tenancy=[_ST % "admin-request-event-context-PUT"],
    ),
    ("admin-series-staff-invites", "POST"): E(
        "generic",
    ),
    ("admin-series-website-asset-detail", "DELETE"): E(
        "generic", roles=[_SR % ("staff_route" if True else "member_or_public_route", "admin-series-website-asset-detail-DELETE")],
    ),
    ("admin-series-website-assets", "POST"): E(
        "generic", roles=[_SR % ("staff_route" if True else "member_or_public_route", "admin-series-website-assets-POST")], tenancy=[_ST % "admin-series-website-assets-POST"],
    ),
    ("admin-series-website-content", "PUT"): E(
        "generic", roles=[_SR % ("staff_route" if True else "member_or_public_route", "admin-series-website-content-PUT")], tenancy=[_ST % "admin-series-website-content-PUT"],
    ),
    ("admin-series-website-delay", "POST"): E(
        "generic",
    ),
    ("admin-series-website-release", "POST"): E(
        "generic",
    ),
    ("event-check-in-station-badge-receipts", "POST"): E(
        "generic",
        states={"live": ["tests/parity_0120/e_b2/test_roster_station.py::test_the_station_serves_the_badge_and_records_prints_as_station"]},
    ),
    ("event-check-in-station-session", "DELETE"): E(
        "generic",
    ),
    ("event-check-in-station-session", "POST"): E(
        "generic",
        states={"live": ["tests/public_pages/test_l1b_withdrawal.py::test_live_withdrawal_blocks_page_resolver_and_private_assets"]},
    ),
    ("event-check-in-station-sync", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_badge_offline_sources_r36_cx11a.py::test_offline_sync_repeats_lease_and_current_source_at_receipt_admission"]},
    ),
}


# EVT-ROLES promotion of the roles and tenancy cells (decisions 733, 1150, 1168, 1169).
from .evtb2_evidence import apply as _apply_evtb2  # noqa: E402
from .evtr_evidence import apply as _apply_evtr  # noqa: E402

_apply_evtb2(EDIT_FLOW_MATRIX)  # EVT-GAP-B2 states cells (decision 1196)

_apply_evtr(EDIT_FLOW_MATRIX)

# EVT-FINISH promotion (decisions 1224, 1228).
from .evtfin_evidence import apply as _apply_evtfin  # noqa: E402

_apply_evtfin(EDIT_FLOW_MATRIX)
