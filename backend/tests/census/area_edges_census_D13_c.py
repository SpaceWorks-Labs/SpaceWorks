"""D13 area edges, ledger cells WP6 (proof grammar: see `area_edges_census_D13_a`)."""
FE = "frontend/src/"
CHANNEL_CONTRACT = "tests/integrations/test_cross_audit_channel_contract_cx9_wp6.py::"
HARDWARE_ROOM = CHANNEL_CONTRACT + "test_real_hardware_producer_retains_room_intent_off_and_new_intent_sends_after_restore"
ROOM_RESTORE = CHANNEL_CONTRACT + "test_room_off_then_restored_new_delivery_preserves_secrets_and_terminal_history"
PERSONAL_CHAT = ("tests/notifications/test_cross_audit_personal_channels_cx9_wp6.py::"
                 "test_chat_uninstall_rotates_only_proof_and_never_replays_retained_private_intent")
CHANNEL_INDEPENDENCE = "tests/test_notification_channel_modules_p10.py::test_one_channel_module_does_not_gate_another"
EACH_CHANNEL = ("tests/modules/test_offstate_notifications.py::"
                "test_each_outbound_channel_off_skips_its_send_and_on_works_without_the_others")
EMAIL_FALLBACK = "tests/notifications_contract/test_resolution.py::test_fallback_requires_both_tenant_and_user_permission"
INBOX_OFF_CHANNELS = ("tests/modules/test_combo_notifications_reports.py::"
                      "test_outbound_channels_still_fan_out_with_the_inbox_module_off")
EMAIL_PRODUCERS = ("tests/modules/test_flow_audit_email_by_module.py::"
                   "test_email_off_records_a_skip_and_sends_nothing_without_raising")
SOURCE_MAP = "tests/modules/test_notification_source_map.py::"
REPAIR = ("tests/maintenance/test_repair_connected_policy_cx11b_g3.py::"
          "test_dispatch_records_channel_off_failure_and_restored_send")
REPORT_SOURCES = ("tests/modules/test_combo_notifications_reports.py::"
                  "test_every_gated_report_refuses_with_its_source_module_off")
REAL_ROOM = ("tests/census/test_connections_census_D13_channels.py::"
             "test_each_real_room_producer_records_the_exact_channel_off_skip_and_restored_send")
REAL_FALLBACK = ("tests/census/test_connections_census_D13_channels.py::"
                 "test_each_real_source_uses_email_fallback_when_its_selected_chat_is_off")
TOMBSTONES = ("tests/census/test_connections_census_D13_tombstones.py::"
              "test_tombstoned_events_rows_travel_through_the_real_retained_pipeline")


def room_channel(extra=()):
    return {
        "originating modules": (REAL_ROOM, HARDWARE_ROOM, "LINK:integrations>events"),
        "notification preferences/email fallback": (REAL_FALLBACK, PERSONAL_CHAT, EMAIL_FALLBACK,
                                                    "LINK:integrations>feature:notifications.member_preferences"),
        "other channels independently off/on": (CHANNEL_INDEPENDENCE, EACH_CHANNEL, *extra),
    }


CELLS_C = {
    203: ("analytics", {
        "every source domain off/on": ("tests/analytics/test_ab_contract_m1f2.py::"
                                       "test_source_module_off_blocks_http_and_direct_source_queries",
                                       "tests/separability/test_module_off_0120_full.py::"
                                       "test_analytics_views_follow_their_area_switch"),
        "tombstones": (TOMBSTONES, "tests/operations/test_booking_report_runtime_contract.py::"
                       "test_booking_reports_have_no_events_membership_or_rail_runtime_dependency",
                       "tests/tombstone/test_printer_devices_7b.py::"
                       "test_tombstoned_device_report_is_unavailable_without_breaking_other_area_coverage"),
        "hosting/report gates": ("tests/analytics_l25/test_credentials.py::test_not_available_on_this_hosting_is_a_typed_409",
                                 "tests/analytics/test_cross_audit_analytics_cx9_wp6.py::"
                                 "test_analytics_summary_off_on_keeps_the_same_connection_and_no_credentials_or_ddl",
                                 "LINK:makerspaces>analytics"),
        "no authority widening": ("tests/analytics_l25/test_access.py::test_view_analytics_alone_does_not_manage_credentials",
                                  "tests/analytics_l25/test_fixed_login_rls.py::test_settings_a_login_sends_cannot_widen_its_scope"),
    }),
    208: ("api_contract", {
        "native-reachable target resolver inventory": (
            "tests/api_r2/test_native_staff_registry_0120.py::"
            "test_registry_walk_every_spa_staff_route_is_resolvable_or_declared_web_only",),
        "generated contracts vs functional edges": (
            "tests/modules/test_switch_matrix_compare.py::test_the_generated_modules_enum_is_exactly_the_registry",
            "tests/modules/test_switch_matrix_snapshot_guard.py::"
            "test_every_gated_route_is_refused_with_a_404_when_its_module_is_off",
            "tests/census/test_connections_census_D13.py::test_link_table_is_exactly_the_discovered_link_set"),
    }),
    212: ("audit", {
        "source area off keeps history and report access": (
            "tests/audit/test_cross_audit_history_cx9_wp6.py::"
            "test_source_switch_off_and_restore_keeps_the_same_authenticated_history",
            "tests/test_audit_area_scope.py::test_audit_trail_export_follows_the_same_filter", "NOLINK:audit>events"),
        "verifier/anchor/export consumers": (
            "tests/test_audit_verification_api.py::test_scope_inventory_custom_and_org_readers_allowed_others_404",
            "tests/tenant_migration/test_audit_anchor_d8.py::test_unavailable_anchor_backend_refuses_without_an_override",
            "tests/data_export/test_portable_audit_references.py::test_exported_audit_target_keeps_a_remappable_pair"),
    }),
    217: ("backup", {
        "optional/tombstoned apps through capture/restore": (TOMBSTONES,
            "tests/backup/test_events_programme_deployment_roundtrip.py::"
            "test_deployment_restore_preserves_disabled_archived_graph_and_two_key_request",
            "NOLINK:backup>events", "NOLINK:backup>membership"),
        "retention/PII/source write gates": ("tests/backup/test_evidence_retention_objects.py::"
                                             "test_expired_evidence_is_captured_as_intentional_absence",
                                             "tests/backup/test_database_grants_h1a.py::"
                                             "test_database_refuses_bypassed_runtime_writer_during_candidate_preparation"),
        "account/staff/card/device authority travel": (
            "tests/backup/test_staff_track_capture.py::test_per_space_archive_and_restore_keep_both_tracks",
            "tests/backup/test_station_credentials_restore.py::"
            "test_a_real_per_space_restore_revokes_that_spaces_station_credentials",
            "tests/backup/test_release_0120_backup_coverage.py::test_platform_and_secret_models_never_travel"),
    }),
    222: ("data_export", {
        "membership/member_accounts/self_export before worker and download": (
            "tests/data_export/test_subject_access.py::test_module_and_feature_off_return_400_and_create_nothing",
            "tests/data_export/test_subject_lifecycle_edges_cx6.py::"
            "test_queued_job_rechecks_access_and_replay_does_not_duplicate_failure",
            "LINK:data_export>membership", "LINK:data_export>feature:membership.self_export"),
        "app tombstones": (TOMBSTONES, "tests/tombstone/test_tenant_migration_removed_surfaces.py::"
                           "test_neighbouring_data_export_route_still_resolves", "LINK:data_export>member_accounts"),
    }),
    228: ("discord", room_channel(("tests/test_notification_channel_modules_p10.py::"
                                   "test_uninstalling_the_module_skips_the_send_and_keeps_the_credential",))),
    234: ("email", {
        "every area producer": (EMAIL_PRODUCERS, "LINK:bookings>email", "LINK:events>email", "LINK:operations>email"),
        "notification preference/inbox state": ("tests/test_email_preferences_f2.py::"
                                                "test_personal_email_opt_out_is_rechecked_before_delivery_and_safety_cannot_be_muted",
                                                "LINK:notifications>email"),
        "auth platform-mail exemption": ("tests/test_email_module_gating.py::test_password_reset_still_sends_with_the_module_off",
                                         "LINK:accounts>email"),
        "SMTP prepared-switch race": ("tests/billing_docs/test_email_recovery_delivery_scope.py::"
                                      "test_reserved_document_leg_skip_is_terminal_and_unique_channel_blocks_fresh_attempt",),
        "document generation": ("tests/billing_docs/test_r2_email.py::"
                                "test_email_module_off_keeps_document_and_blocks_its_attachment",),
    }),
    240: ("frontend_shell", {
        "public TV/combined calendars": (FE + "features/stats/PublicStatsPage.test.tsx::"
                                         "explains when the Space Manager has TV mode off",
                                         FE + "features/members/calendarFeeds/MemberCalendarLinks.test.tsx::"
                                         "shows each link only while its switch is on"),
        "money/rail": (FE + "features/members/MemberAreaPortal.test.tsx::"
                       "keeps borrower debts available with no membership or payment rail module",),
        "membership/accounts": (FE + "features/members/MemberAreaAdmission.test.tsx::"
                                "does not call admission endpoints when the membership module is off",),
        "notification/email UI": (FE + "features/staff/SettingsHub.test.tsx::"
                                  "keeps channel setup independent of the notifications inbox module",),
    }),
    247: ("mattermost", room_channel((ROOM_RESTORE,))),
    253: ("notifications", {
        "every business source x inbox/channel/email/push": (
            SOURCE_MAP + "test_emit_notification_writes_nothing_while_the_source_module_is_off",
            "tests/notifications/test_cross_audit_upstream_fanout_cx9_wp6.py::"
            "test_real_source_or_transport_off_retains_history_and_restored_new_intent_sends",
            INBOX_OFF_CHANNELS, "LINK:integrations>notifications"),
        "mandatory auth mail exemption": ("tests/test_email_module_gating.py::"
                                          "test_email_verification_still_sends_with_the_module_off",),
        "member route shapes": ("tests/notifications/test_inbox_routes_cx11b_g6.py::"
                                "test_personal_route_effect_and_standing_survive_each_independent_switch",),
    }),
    259: ("platform", {
        "source freeze/read-only/suspension vs settlement": (
            "tests/r2_superadmin_local/test_suspend_refuses_every_surface.py::test_money_already_sent_still_settles",
            "tests/space_controls/test_cross_audit_write_policy_cx9_wp6.py::"
            "test_revoked_root_is_rechecked_and_settlement_keeps_its_narrow_permit"),
        "retention fan-out": ("tests/space_controls/test_cross_audit_gate_interconnections_cx9_wp6.py::"
                              "test_fanout_permits_are_narrow_and_restore_after_exit",),
        "optional host apps": ("tests/hosting_requests/test_self_host_inert.py::"
                               "test_every_route_404s_and_config_has_no_flag_on_self_host",
                               "LINK:managed_hosting>notifications"),
        "own/hosted conversions": ("tests/tenant_migration/test_selfhost_move_roundtrip.py::"
                                   "test_a_space_moves_to_a_fresh_server_and_its_staff_sign_in_there",
                                   "tests/bookings/test_j2_workflow.py::test_booking_quota_is_dormant_self_host_and_enforced_managed"),
    }),
    266: ("reports", {
        "each source module off/on": (REPORT_SOURCES, "tests/modules/test_reports_hidden_when_off.py::"
                                      "test_off_module_reports_are_absent_and_come_back_when_switched_on",
                                      "LINK:operations>events", "LINK:operations>bookings"),
        "view_audit area narrowing": ("tests/test_audit_area_scope.py::test_audit_activity_reports_count_only_the_readers_areas",),
        "email-off schedules": ("tests/operations/test_report_schedules.py::"
                                "test_email_module_off_marks_the_email_leg_failed_and_run_now_returns_the_delivery",),
        "membership/ledger": ("tests/modules/test_offstate_reports.py::test_membership_off_hides_member_activity_and_on_restores_it",
                              "tests/modules/test_combo_notifications_reports.py::"
                              "test_payment_reconciliation_report_answers_with_payments_uninstalled"),
        "organization unions": ("tests/operations/test_org_report_scope.py::"
                                "test_makerspace_missing_a_report_source_module_is_excluded",),
    }),
    272: ("slack", room_channel((INBOX_OFF_CHANNELS,))),
    278: ("sms", {
        "source domains": (REPAIR, "tests/messaging/test_pipeline_m1h_b.py::test_changes_after_enqueue_skip_at_delivery",
                           "LINK:notifications>sms"),
        "notifications": ("tests/messaging/test_delivery_rechecks_m1h.py::"
                          "test_inbox_module_removal_does_not_disable_addressed_messaging",),
        "own/platform credential choice": ("tests/messaging/test_resolver_m1h.py::"
                                           "test_own_precedence_broken_own_no_fallback_and_platform_switch",),
        "email fallback": (EMAIL_FALLBACK,),
    }),
    284: ("telegram", {
        "originating workflow sources vs room and personal": (HARDWARE_ROOM, PERSONAL_CHAT, "LINK:maintenance>telegram"),
        "inbox/email fallback": (REAL_FALLBACK, "tests/notifications_contract/test_resolution.py::"
                                 "test_verified_chat_prevents_optional_email_fallback",
                                 "tests/notifications_contract/test_resolution.py::"
                                 "test_return_reminder_email_is_independent_of_chat_and_module"),
        "membership changes": ("tests/notifications_contract/test_resolution.py::test_live_eligibility_reloads_every_predicate",
                               "tests/notifications_contract/test_resolution.py::"
                               "test_module_reinstall_never_reactivates_personal_consent"),
    }),
    289: ("tenant_migration", {
        "app tombstone/optional absence": (TOMBSTONES, "tests/tombstone/test_tenant_migration_removed_surfaces.py::"
                                           "test_no_tenant_migration_route_resolves",
                                           "tests/tenant_migration/test_cross_audit_publication_cx9_wp6.py::"
                                           "test_unchanged_money_publishes_once_with_or_without_the_optional_rail",
                                           "NOLINK:tenant_migration>events"),
        "source/target switch mismatch": ("tests/tenant_migration/test_projection_behaviors_d8.py::"
                                          "test_public_machine_visibility_uses_post_projection_module_and_visibility_values",),
        "pending money": ("tests/tenant_migration/test_money_drift_d5.py::"
                          "test_settling_a_captured_debt_after_the_freeze_refuses_publication",),
        "identity authority reconstruction": ("tests/tenant_migration/test_person_portability.py::"
                                              "test_a_linked_person_gets_staff_roles_revoked_unless_granted",),
    }),
    295: ("webhook", {
        "every source/notifications vs signed delivery": (
            "tests/test_webhook_channel.py::test_module_off_skips_instead_of_sending", HARDWARE_ROOM,
            "LINK:integrations>notifications"),
        "own credentials": ("tests/integrations/test_cross_audit_endpoint_creators_cx9_wp6.py::"
                            "test_channel_creator_off_on_keeps_existing_ciphertext_and_restores_exact_payload",),
        "other channels, both states": (ROOM_RESTORE, EACH_CHANNEL),
    }),
    301: ("whatsapp", {
        "source domains/inbox/email": (REPAIR, "LINK:notifications>whatsapp", "LINK:integrations>notifications"),
        "own/platform resolution": ("tests/messaging/test_resolver_m1h.py::test_whatsapp_resolution_and_incomplete_own",
                                    "tests/open_items_0120/test_platform_fallback_240.py::"
                                    "test_whatsapp_platform_sender_resolves_with_hosting_off"),
        "temporal (24h window) fallback": ("tests/notifications_contract/test_timing_whatsapp.py::"
                                           "test_only_approved_template_or_live_inbound_window_allows_whatsapp",
                                           "tests/p2_wa_meta/test_provider.py::test_free_text_outside_window_requires_binding"),
    }),
}
