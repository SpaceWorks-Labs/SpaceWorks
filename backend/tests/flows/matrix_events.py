"""Edit-flow registry for the `events` module (part 1/6) (decision 1123). GENERATED-SEED: promote `seen` evidence
into `states`/`roles`/`tenancy` as the FLOW lane reviews it; missing states count as uncovered."""
from tests.flows.matrix_kit import E

_SR = "tests/flows/test_sweep_events.py::test_roles_sweep_%s[%s]"  # EVT-GAP-A sweep (decisions 1094, 1150)
_ST = "tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[%s]"

EDIT_FLOW_MATRIX = {
    ("admin-direct-loan-event-context", "DELETE"): E(
        "generic", tenancy=[_ST % "admin-direct-loan-event-context-DELETE"],
    ),
    ("admin-direct-loan-event-context", "PUT"): E(
        "generic", tenancy=[_ST % "admin-direct-loan-event-context-PUT"],
    ),
    ("admin-event-addon-detail", "DELETE"): E(
        'generic',
        states={'live': ['tests/events/test_states_money_evtgb.py::test_addon_create_patch_delete_in_every_event_state', 'tests/events/test_ticketing_staff_routes_mod2.py::test_addon_price_is_frozen_once_an_order_line_references_it_and_delete_is_refused'], 'closed_or_archived': ['tests/events/test_states_money_evtgb.py::test_addon_create_patch_delete_in_every_event_state']},
        roles=['tests/events/test_ticketing_staff_routes_mod2.py::test_addon_detail_refuses_signed_out_other_tenant_and_a_plain_member'],
        tenancy=['tests/events/test_ticketing_staff_routes_mod2.py::test_addon_detail_refuses_signed_out_other_tenant_and_a_plain_member'],
    ),
    ("admin-event-addon-detail", "PATCH"): E(
        'generic',
        states={'live': ['tests/events/test_states_money_evtgb.py::test_addon_create_patch_delete_in_every_event_state', 'tests/events/test_ticketing_staff_routes_mod2.py::test_addon_price_is_frozen_once_an_order_line_references_it_and_delete_is_refused'], 'closed_or_archived': ['tests/events/test_states_money_evtgb.py::test_addon_create_patch_delete_in_every_event_state']},
        roles=['tests/events/test_ticketing_staff_routes_mod2.py::test_addon_detail_refuses_signed_out_other_tenant_and_a_plain_member'],
        tenancy=['tests/events/test_ticketing_staff_routes_mod2.py::test_addon_detail_refuses_signed_out_other_tenant_and_a_plain_member'],
    ),
    ("admin-event-addons", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_addons.py::test_staff_addon_api_and_feature_switch', 'tests/events/test_states_money_evtgb.py::test_addon_create_patch_delete_in_every_event_state'], 'closed_or_archived': ['tests/events/test_states_money_evtgb.py::test_addon_create_patch_delete_in_every_event_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-addons-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-addons-POST]'],
    ),
    ("admin-event-audience-organizations", "PUT"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-audience-organizations-PUT")], tenancy=[_ST % "admin-event-audience-organizations-PUT"],
    ),
    ("admin-event-badge-desk", "POST"): E(
        "generic", states={"live": ["tests/events/test_unit_scope_wider_1_badges.py::test_the_persons_own_code_prints_one_badge_with_the_printed_parts_only"],
                           "closed_or_archived": ["tests/flows/test_d11_writes_g.py::test_a_closed_space_refuses_the_write[admin-event-badge-desk-post-archived]"]},
        roles=["tests/census/test_badge_print_roles_census_D07.py::test_badge_printing_requires_local_check_in_authority"],
        tenancy=["tests/flows/test_d11_writes_g.py::test_the_badge_desk_scan_is_concealed_from_a_member_and_another_space"],
    ),
    ("admin-event-badge-print-receipts", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_badge_receipt_admission_r36_cx11a.py::test_desk_receipt_refuses_active_downgrade_or_either_badge_switch_at_shared_admission", "tests/parity_0120/e_b2/test_prints.py::test_another_events_registration_is_never_recorded", "tests/parity_0120/e_b2/test_prints.py::test_receipts_are_idempotent_by_operation_id_and_audited_without_names"], "closed_or_archived": ["tests/parity_0120/e_b2/test_prints.py::test_a_receipt_row_cannot_be_changed_or_deleted"]},
        roles=["tests/parity_0120/e_b2/test_prints.py::test_a_receipt_row_cannot_be_changed_or_deleted"],
        tenancy=["tests/parity_0120/e_b2/test_prints.py::test_the_routes_are_404_while_the_desk_switch_is_off"],
    ),
    ("admin-event-badge-template", "PUT"): E(
        "generic", tenancy=[_ST % "admin-event-badge-template-PUT"],
        states={"live": ["tests/events/test_staff_grant_review_permissions.py::test_saved_sensitive_badges_require_roster_authority"]},
        roles=["tests/events/test_staff_grant_review_permissions.py::test_saved_sensitive_badges_require_roster_authority"],
    ),
    ("admin-event-badges-pdf", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_staff_grant_review_permissions.py::test_check_in_only_can_print_safe_saved_badges", "tests/events/test_staff_grant_review_permissions.py::test_saved_sensitive_badges_require_roster_authority", "tests/fixed_roles/test_event_manager_badges.py::test_check_in_only_grant_cannot_print_custom_answers"]},
        roles=["tests/events/test_staff_grant_review_permissions.py::test_check_in_only_can_print_safe_saved_badges", "tests/events/test_staff_grant_review_permissions.py::test_saved_sensitive_badges_require_roster_authority", "tests/fixed_roles/test_event_manager_badges.py::test_check_in_only_grant_cannot_print_custom_answers"],
        tenancy=["tests/fixed_roles/test_event_manager_badges.py::test_event_manager_cannot_print_another_makerspaces_badges"],
    ),
    ("admin-event-booking-link", "POST"): E(
        "generic", tenancy=[_ST % "admin-event-booking-link-POST"],
    ),
    ("admin-event-booking-replacement", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/accounts/saved_details/test_intents.py::test_expired_preparation_and_changed_schema_reject_before_insert", "tests/admin_api/test_flow_staff_matrix_1_0_0.py::test_retired_staff_writers_refuse_in_every_case", "tests/bookings/test_booking_feed.py::test_wrong_tenant_module_off_and_revoked_owner_are_refused"], "live": ["tests/accounts/test_channel_activity.py::test_web_activity_cache_tracks_local_midnight_inside_one_utc_hour", "tests/accounts/test_mfa_challenge_purpose.py::test_reauth_intent_challenge_never_completes_a_sign_in", "tests/accounts/test_superadmin_space_surfaces.py::test_control_page_links_each_console_tab_on_that_space"]},
        roles=["tests/analytics/test_c_contract_m1f2.py::test_member_report_cannot_accidentally_be_enabled_for_delivery", "tests/analytics/test_dashboards_m1f4.py::test_changed_report_actions_cannot_be_bypassed_by_widget_metadata", "tests/analytics/test_report_role_access_conditions_246.py::test_accountability_page_follows_manage_members_or_view_inventory"],
        tenancy=["tests/bookings/test_booking_feed.py::test_wrong_tenant_module_off_and_revoked_owner_are_refused", "tests/bookings/test_cross_audit_schedule_edges_cx9_wp2.py::test_both_dst_changes_use_the_tenant_opening_interval_in_elapsed_time", "tests/bookings/test_grant_discovery_queries.py::test_batch_and_single_tenant_use_same_feature_prerequisites"],
    ),
    ("admin-event-broadcast-cancel", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/events/programme/communications/test_broadcast_schedule.py::test_cancel_http_requires_v2_command_and_preserves_v1_empty_body"], "live": ["tests/events/test_lane_d_broadcasts.py::test_staff_broadcast_route_permission_matrix"]},
        roles=["tests/events/test_lane_d_broadcasts.py::test_staff_broadcast_route_permission_matrix"],
    ),
    ("admin-event-broadcast-queue", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_lane_d_broadcasts.py::test_staff_broadcast_route_permission_matrix"]},
        roles=["tests/events/test_lane_d_broadcasts.py::test_staff_broadcast_route_permission_matrix"],
    ),
    ("admin-event-broadcasts", "POST"): E(
        "generic", tenancy=[_ST % "admin-event-broadcasts-POST"],
        states={"closed_or_archived": ["tests/events/programme/communications/test_broadcast_schedule.py::test_cancel_after_due_release_still_stops_unclaimed_worker", "tests/events/programme/communications/test_broadcast_schedule.py::test_cancel_http_requires_v2_command_and_preserves_v1_empty_body", "tests/events/programme/communications/test_broadcast_schedule.py::test_cancel_service_requires_cas_and_replays_without_second_mutation"], "live": ["tests/events/programme/communications/test_broadcast_schedule.py::test_changed_audience_refuses_stale_selection", "tests/events/programme/communications/test_broadcast_schedule.py::test_deadline_and_confirmation_cannot_be_bypassed_by_old_queue", "tests/events/programme/communications/test_broadcast_schedule.py::test_preview_is_immutable_replayable_and_content_is_encrypted"]},
        roles=["tests/events/programme/communications/test_broadcast_schedule.py::test_deadline_and_confirmation_cannot_be_bypassed_by_old_queue", "tests/events/test_lane_d_broadcasts.py::test_staff_broadcast_route_permission_matrix"],
    ),
    ("admin-event-bulk-invites", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-bulk-invites-POST")], tenancy=[_ST % "admin-event-bulk-invites-POST"],
        states={"live": ["tests/events/test_lane_d_invitation_navigation.py::test_inaccessible_event_rejects_mail_before_creating_invites", "tests/events/test_lane_d_invitation_navigation.py::test_private_event_still_accepts_allowlist_only_invitations"]},
    ),
    ("admin-event-card-job-preview", "POST"): E(
        "generic", tenancy=[_ST % "admin-event-card-job-preview-POST"],
        states={"live": ["tests/idcards_best/test_cards_best.py::test_event_card_print_filters_by_role_and_check_in_and_previews"]},
        roles=["tests/idcards_best/test_cards_best.py::test_event_card_print_filters_by_role_and_check_in_and_previews"],
    ),
    ("admin-event-card-jobs", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-card-jobs-POST")], tenancy=[_ST % "admin-event-card-jobs-POST"],
        states={"live": ["tests/parity_0120/e_b2/test_prints.py::test_a_bulk_job_records_receipts_when_queued_and_is_refused_over_the_limit"]},
    ),
    ("admin-event-card-scan", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-card-scan-POST")],
        states={"live": ["tests/l3_local/test_event_cards.py::test_door_scan_finds_the_registration_and_checks_in"]},
    ),
    ("admin-event-card-settings", "PUT"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-card-settings-PUT")], tenancy=[_ST % "admin-event-card-settings-PUT"],
        states={"live": ["tests/l3_gap/test_approval_levels.py::test_event_level_null_clears_and_reports_the_inherited_value", "tests/l3_local/test_event_cards.py::test_first_aid_extras_only_behind_the_event_switch"]},
    ),
    ("admin-event-categories", "POST"): E(
        'generic',
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-categories-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-categories-POST]'],
        na={'live': 'a create route: the new object has no prior state (the makerspace is only its container), so no live or closed variant of it exists', 'closed_or_archived': 'a create route: the new object has no prior state (the makerspace is only its container), so no live or closed variant of it exists'},
    ),
    ("admin-event-category-detail", "DELETE"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-category-detail-DELETE")],
    ),
    ("admin-event-category-detail", "PATCH"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-category-detail-PATCH")],
    ),
    ("admin-event-certificate-artwork-finalize", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-certificate-artwork-finalize-POST")],
    ),
    ("admin-event-certificate-artwork-presign", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-certificate-artwork-presign-POST")], tenancy=[_ST % "admin-event-certificate-artwork-presign-POST"],
    ),
    ("admin-event-certificate-preview", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-certificate-preview-POST")], tenancy=[_ST % "admin-event-certificate-preview-POST"],
        states={"live": ["tests/census/test_previews_census_D02.py::test_preview_changed_intent_under_the_same_key_is_an_exact_conflict", "tests/census/test_previews_census_D02.py::test_preview_identical_retry_has_the_exact_answer_and_no_additional_effect", "tests/events/test_lane_e_designs.py::test_preview_is_sample_only_throttled_and_private"]},
    ),
    ("admin-event-certificate-reissue", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_authority_preparation_r35_cx11a.py::test_reissue_repeats_full_manager_authority_at_recipient_preparation"]},
    ),
    ("admin-event-certificate-revoke", "POST"): E(
        "generic",
    ),
    ("admin-event-certificate-template", "POST"): E(
        "generic", tenancy=[_ST % "admin-event-certificate-template-POST"],
        states={"live": ["tests/events/test_lane_e_designs.py::test_designer_permission_vocabulary_does_not_confer_other_authority", "tests/events/test_lane_e_designs.py::test_fractional_grid_survives_preview_revision_read_and_issuance"]},
        roles=["tests/events/test_lane_e_designs.py::test_designer_permission_vocabulary_does_not_confer_other_authority"],
    ),
    ("admin-event-certificate-template", "PUT"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-certificate-template-PUT")], tenancy=[_ST % "admin-event-certificate-template-PUT"],
    ),
    ("admin-event-check-in-offline-sync", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-check-in-offline-sync-POST")], tenancy=[_ST % "admin-event-check-in-offline-sync-POST"],
        states={"live": ["tests/census/test_checkin_sync_census_D02.py::test_offline_sync_changed_item_under_a_used_operation_is_a_typed_conflict", "tests/census/test_checkin_sync_census_D02.py::test_offline_sync_retry_is_a_duplicate_operation_with_one_check_in", "tests/parity_0120/e_b2/test_roster_station.py::test_offline_receipts_ride_the_sync_batch_and_are_counted_when_they_sync"]},
    ),
    ("admin-event-check-in-resolve", "POST"): E(
        "generic",
        states={"live": ["tests/accounts/test_authority_change_notifications.py::test_grant_change_revoke_confirmations_without_membership_module", "tests/accounts/test_contract_guards_m1d.py::test_phase_1d_routes_pass_real_claim_inspection_and_explicit_matrix", "tests/accounts/test_mobile_associations_m1e.py::test_association_proxies_are_exact_and_never_reach_control_or_tunnel_snippets"], "closed_or_archived": ["tests/events/programme/credentials/test_credentials.py::test_rotation_replay_and_cancel_never_resurrects_old_generation", "tests/events/test_event_checkin_waiver_state_p14.py::test_a_registered_row_on_a_cancelled_event_is_not_confirmable", "tests/events/test_registration_cancel_api.py::test_cancel_routes_have_schemas_and_correct_origin_scope"]},
        roles=["tests/backup/test_producer_capability_installer_p1.py::test_installer_imports_in_a_bare_container_without_django_settings", "tests/billing_docs/test_email_recovery_refusals.py::test_denied_reemit_cannot_authorize_email_on_other_channel_retry", "tests/capabilities_behavior.py::test_frontend_feature_definitions_match_the_backend"],
        tenancy=["tests/accounts/test_security_purpose_fanout.py::test_tenant_bound_loss_fans_out_only_to_owners_existing_media_across_spaces", "tests/api_r2/test_native_contract_0120.py::test_staff_route_is_staff_classed_and_resolves_the_native_header_tenant", "tests/census/test_connections_census_D13_deployment_readers.py::test_cold_start_availability_readers_keep_tenant_configuration"],
    ),
    ("admin-event-check-in-station", "DELETE"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-check-in-station-DELETE")], tenancy=[_ST % "admin-event-check-in-station-DELETE"],
        states={"live": ["tests/events/test_event_checkin_station.py::test_disable_refuses_sessions_and_rotation_reenables_the_same_station", "tests/events/test_event_checkin_station.py::test_uniform_public_failure_does_not_enumerate_station_state"]},
    ),
    ("admin-event-check-in-station-reveal", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-check-in-station-reveal-POST")], tenancy=[_ST % "admin-event-check-in-station-reveal-POST"],
        states={"live": ["tests/events/test_event_checkin_station.py::test_pin_is_hashed_encrypted_rotatable_and_reveal_is_step_up_audited", "tests/events/test_event_checkin_station.py::test_reveal_preserves_step_up_error_codes"]},
    ),
    ("admin-event-check-in-station-rotate", "POST"): E(
        "generic",
        states={"live": ["tests/admin_api/test_defects_593_d07_r2.py::test_a_space_manager_cannot_reach_the_superadmin_writes", "tests/admin_api/test_defects_593_d07_r2.py::test_audit_log_and_activity_lists_refuse_handover_with_403_and_keep_reader_scope", "tests/admin_api/test_defects_593_d07_r2.py::test_domain_settings_get_and_patch_refuse_standing_without_the_action_with_403"], "closed_or_archived": ["tests/bookings/test_bk_d_reminder_review.py::test_pending_legacy_duplicate_keeps_already_delivered_replacement_closed", "tests/card_designs/test_canva_holder_values.py::test_a_revoked_card_is_not_previewable", "tests/event_designs/test_event_design_studio.py::test_a_cancelled_or_foreign_registration_and_a_stranger_cannot_be_previewed"]},
        roles=["tests/admin_api/test_defects_593_d07_r2.py::test_a_space_manager_cannot_reach_the_superadmin_writes", "tests/admin_api/test_defects_593_d07_r2.py::test_audit_log_and_activity_lists_refuse_handover_with_403_and_keep_reader_scope", "tests/admin_api/test_defects_593_d07_r2.py::test_domain_settings_get_and_patch_refuse_standing_without_the_action_with_403"],
        tenancy=["tests/bookings/test_organization_booking_conditions_246.py::test_a_manager_of_another_space_cannot_use_this_spaces_resource", "tests/bookings/test_organization_booking_conditions_246.py::test_both_routes_are_404_while_the_switch_is_off_and_nothing_is_booked", "tests/card_designs/test_canva_holder_values.py::test_a_holder_of_another_space_is_404_and_so_is_an_unknown_id"],
    ),
    ("admin-event-collaboration-remove", "POST"): E(
        "generic",
        states={"closed_or_archived": ["tests/events/test_event_collaboration_scope_p14.py::test_removing_one_collaborator_works_even_if_another_was_archived"]},
    ),
    ("admin-event-collaboration-respond", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_event_collaboration_scope_p14.py::test_a_collaborator_accepts_its_own_invitation", "tests/events/test_event_collaboration_scope_p14.py::test_a_host_cannot_accept_on_a_collaborators_behalf", "tests/events/test_event_collaboration_scope_p14.py::test_responding_to_an_already_removed_invitation_is_a_404_not_a_500"]},
        roles=["tests/events/test_event_collaboration_scope_p14.py::test_a_host_cannot_accept_on_a_collaborators_behalf"],
        tenancy=["tests/events/test_event_collaboration_scope_p14.py::test_responding_to_an_already_removed_invitation_is_a_404_not_a_500"],
    ),
    ("admin-event-collaborators", "PUT"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-collaborators-PUT")], tenancy=[_ST % "admin-event-collaborators-PUT"],
        states={"live": ["tests/events/test_event_series_collaboration.py::test_projected_occurrence_collaborators_must_be_managed_on_series"]},
    ),
    ("admin-event-complete", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_admin_api.py::test_all_mutations_emit_audit_rows', 'tests/events/test_admin_api.py::test_managers_and_visible_superadmins_succeed', 'tests/events/test_states_lifecycle_evtgb.py::test_event_lifecycle_action_in_every_state'], 'closed_or_archived': ['tests/events/test_states_lifecycle_evtgb.py::test_event_lifecycle_action_in_every_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-complete-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-complete-POST]'],
    ),
    ("admin-event-create-with-room", "POST"): E(
        'generic',
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-create-with-room-POST]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-create-with-room-POST]'],
        na={'live': 'a create route: the new object has no prior state (the makerspace is only its container), so no live or closed variant of it exists', 'closed_or_archived': 'a create route: the new object has no prior state (the makerspace is only its container), so no live or closed variant of it exists'},
    ),
    ("admin-event-detail", "DELETE"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-detail-DELETE")],
        states={"live": ["tests/parity_0120/e_b5/test_draft_delete.py::test_cross_tenant_delete_is_404", "tests/parity_0120/e_b5/test_draft_delete.py::test_draft_with_a_registration_or_a_charge_is_refused", "tests/parity_0120/e_b5/test_draft_delete.py::test_draft_with_an_order_is_refused"], "closed_or_archived": ["tests/parity_0120/e_b5/test_draft_delete.py::test_empty_draft_is_deleted_and_audited"]},
        tenancy=["tests/parity_0120/e_b5/test_draft_delete.py::test_cross_tenant_delete_is_404"],
    ),
    ("admin-event-duplicate", "POST"): E(
        "generic",
        states={"live": ["tests/events/test_duplicate_authority.py::test_scoped_editor_cannot_duplicate_even_with_every_resource_permission", "tests/events/test_duplicate_authority.py::test_tenant_manager_can_duplicate_and_read_the_audited_draft", "tests/events/test_lane_b_clone.py::test_clone_copies_configuration_fresh_tokens_assets_and_declared_children_only"]},
        roles=["tests/events/test_duplicate_authority.py::test_scoped_editor_cannot_duplicate_even_with_every_resource_permission"],
        tenancy=["tests/events/test_duplicate_authority.py::test_tenant_manager_can_duplicate_and_read_the_audited_draft", "tests/events/test_lane_b_clone.py::test_clone_rejects_foreign_image_key_before_storage_copy", "tests/events/test_lane_b_clone.py::test_clone_requires_tenant_management_even_for_edit_details_grant"],
    ),
    ("admin-event-embed-policy", "PUT"): E(
        'generic',
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-embed-policy-PUT]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-embed-policy-PUT]'],
        na={'live': 'a makerspace-level setting: there is no event or series in the path, so there is no object state to vary (its module and feature switches are covered by the switch matrix)', 'closed_or_archived': 'a makerspace-level setting: there is no event or series in the path, so there is no object state to vary (its module and feature switches are covered by the switch matrix)'},
    ),
    ("admin-event-feedback-survey", "PUT"): E(
        "generic", tenancy=[_ST % "admin-event-feedback-survey-PUT"],
        states={"live": ["tests/events/test_staff_grant_operation_matrix.py::test_feedback_designer_cannot_enable_or_disable_certificate_issuance"]},
        roles=["tests/events/test_staff_grant_operation_matrix.py::test_feedback_designer_cannot_enable_or_disable_certificate_issuance"],
    ),
    ("admin-event-feedback-survey-close", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-feedback-survey-close-POST")], tenancy=[_ST % "admin-event-feedback-survey-close-POST"],
    ),
    ("admin-event-feedback-survey-open", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-feedback-survey-open-POST")], tenancy=[_ST % "admin-event-feedback-survey-open-POST"],
    ),
    ("admin-event-feedback-template", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-feedback-template-POST")], tenancy=[_ST % "admin-event-feedback-template-POST"],
        states={"live": ["tests/events/test_lane_b_staff_api.py::test_each_static_template_requires_edit_details_and_audits_the_template_key", "tests/events/test_lane_b_staff_api.py::test_template_refuses_any_response_even_if_no_question_ids_have_been_marked_answered", "tests/events/test_lane_b_staff_api.py::test_templates_refuse_invalid_key_and_registration_only_authority"]},
    ),
    ("admin-event-id-card", "PATCH"): E(
        "generic",
        states={"live": ["tests/l3_local/test_event_cards.py::test_event_designs_api_and_card_list_revoke_role", "tests/parity_0120/e_b2/test_roles.py::test_patch_sets_the_role_and_needs_edit_authority"]},
        roles=["tests/l3_local/test_event_cards.py::test_event_designs_api_and_card_list_revoke_role", "tests/parity_0120/e_b2/test_roles.py::test_patch_sets_the_role_and_needs_edit_authority"],
    ),
    ("admin-event-id-card-revoke", "POST"): E(
        "generic",
        states={"live": ["tests/l3_local/test_event_cards.py::test_event_designs_api_and_card_list_revoke_role"]},
        roles=["tests/l3_local/test_event_cards.py::test_event_designs_api_and_card_list_revoke_role"],
    ),
    ("admin-event-id-cards", "POST"): E(
        "generic", tenancy=[_ST % "admin-event-id-cards-POST"],
        states={"live": ["tests/l3_local/test_event_cards.py::test_event_designs_api_and_card_list_revoke_role"]},
        roles=["tests/l3_local/test_event_cards.py::test_event_designs_api_and_card_list_revoke_role"],
    ),
    ("admin-event-image", "DELETE"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-image-DELETE")], tenancy=[_ST % "admin-event-image-DELETE"],
    ),
    ("admin-event-image", "POST"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-image-POST")], tenancy=[_ST % "admin-event-image-POST"],
    ),
    ("admin-event-image", "PUT"): E(
        "generic", roles=[_SR % ("staff_route", "admin-event-image-PUT")], tenancy=[_ST % "admin-event-image-PUT"],
    ),
    ("admin-event-invite-revoke", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_event_invites.py::test_staff_invites_are_tenant_scoped_and_codes_are_returned_once', 'tests/events/test_states_access_evtgb.py::test_event_invite_create_then_revoke_twice_in_every_event_state'], 'closed_or_archived': ['tests/events/test_states_access_evtgb.py::test_event_invite_create_then_revoke_twice_in_every_event_state']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-invite-revoke]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-invite-revoke]'],
    ),
    ("admin-event-invites", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_event_invites.py::test_staff_invites_are_tenant_scoped_and_codes_are_returned_once', 'tests/modules/test_family_events_only.py::test_events_only_create_publish_detail_register_offline_settle_checkin', 'tests/events/test_states_access_evtgb.py::test_event_invite_create_then_revoke_twice_in_every_event_state'], 'closed_or_archived': ['tests/events/test_states_access_evtgb.py::test_event_invite_create_then_revoke_twice_in_every_event_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-invites-POST]'],
        tenancy=['tests/events/test_event_invites.py::test_staff_invites_are_tenant_scoped_and_codes_are_returned_once'],
    ),
    ("admin-event-list-create", "POST"): E(
        'generic',
        roles=['tests/events/test_admin_api.py::test_create_is_draft_and_patch_cannot_change_owned_fields', 'tests/events/test_wp3_registration_lifecycle_cx9.py::test_c1_c6_publish_is_once_only_with_one_audit_and_forbidden_transition_is_typed'],
        tenancy=['tests/events/test_l1_settings.py::test_dy63_host_options_and_hosting_in_another_space_the_actor_runs_events_in'],
        na={'live': 'a create route: the new object has no prior state (the makerspace is only its container), so no live or closed variant of it exists', 'closed_or_archived': 'a create route: the new object has no prior state (the makerspace is only its container), so no live or closed variant of it exists'},
    ),
    ("admin-event-machine-use-cost", "POST"): E(
        "generic", tenancy=[_ST % "admin-event-machine-use-cost-POST"],
    ),
    ("admin-event-organizers", "PUT"): E(
        'generic',
        states={'live': ['tests/events/test_event_organizer_management.py::test_assignment_requires_active_membership_in_each_new_organization', 'tests/events/test_event_organizer_management.py::test_module_off_refuses_mutation_but_retains_bridge', 'tests/events/test_event_organizer_management.py::test_replace_organizers_is_action_scoped_atomic_and_audited', 'tests/events/test_states_access_evtgb.py::test_organizers_replace_and_clear_in_every_event_state'], 'closed_or_archived': ['tests/events/test_states_access_evtgb.py::test_organizers_replace_and_clear_in_every_event_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-organizers-PUT]'],
        tenancy=['tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[admin-event-organizers-PUT]'],
    ),
    ("admin-event-pass-type-detail", "PATCH"): E(
        'generic',
        states={'live': ['tests/events/test_states_money_evtgb.py::test_series_pass_type_create_and_patch_in_every_series_state'], 'closed_or_archived': ['tests/events/test_states_money_evtgb.py::test_series_pass_type_create_and_patch_in_every_series_state']},
        roles=['tests/events/test_states_money_evtgb.py::test_pass_type_detail_refuses_anonymous_wrong_role_and_foreign_exactly_like_a_missing_id'],
        tenancy=['tests/events/test_states_money_evtgb.py::test_pass_type_detail_refuses_anonymous_wrong_role_and_foreign_exactly_like_a_missing_id'],
    ),
    ("admin-event-promo-revoke", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_promo_codes.py::test_staff_promo_create_list_and_revoke_hide_secret_and_cross_tenant', 'tests/events/test_states_money_evtgb.py::test_promo_create_then_revoke_in_every_event_state'], 'closed_or_archived': ['tests/events/test_states_money_evtgb.py::test_promo_create_then_revoke_in_every_event_state']},
        roles=['tests/flows/test_sweep_events_obj_evtgb.py::test_roles_obj[admin-event-promo-revoke]'],
        tenancy=['tests/flows/test_sweep_events_obj_evtgb.py::test_tenancy_obj_foreign_id_equals_missing_id[admin-event-promo-revoke]'],
    ),
    ("admin-event-promos", "POST"): E(
        'generic',
        states={'live': ['tests/events/test_promo_codes.py::test_staff_promo_create_list_and_revoke_hide_secret_and_cross_tenant', 'tests/events/test_states_money_evtgb.py::test_promo_create_then_revoke_in_every_event_state'], 'closed_or_archived': ['tests/events/test_states_money_evtgb.py::test_promo_create_then_revoke_in_every_event_state']},
        roles=['tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[admin-event-promos-POST]'],
        tenancy=['tests/events/test_promo_codes.py::test_staff_promo_create_list_and_revoke_hide_secret_and_cross_tenant'],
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
