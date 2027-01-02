"""D13 area edges, ledger cells WP2, WP4 and WP5 (proof grammar: see `area_edges_census_D13_a`)."""
OFFSTATE_IDENTITY = "tests/modules/test_offstate_identity.py::"
OFFSTATE_MONEY = "tests/modules/test_offstate_money.py::"
MONEY_HOURS = ("tests/bookings/test_cross_audit_money_hours_cx9_wp2.py::"
               "test_membership_off_uses_no_plan_hours_and_restoration_keeps_original_usage_and_debt")
MACHINE_TIME = ("tests/bookings/test_machine_admission_switches_cx5.py::"
                "test_booking_and_machine_switches_refuse_then_restore_without_a_partial_booking")
SIGNED_VERBS = ("tests/devices/test_signed_switch_census_cx9_wp2r3b.py::"
                "test_every_signed_verb_refuses_each_independent_parent_without_domain_writes")
OWNER_INTAKE = "tests/machines/test_owner_job_routes_cx11b_g2.py::test_resubmit_rechecks_each_public_intake_dependency"
EVENT_MACHINE = "tests/modules/test_flow_audit_event_machine_use.py::"
CHARGE_SEAMS = ("tests/payments/test_charge_seams_cx11b_p2.py::"
                "test_charge_seam_attempts_no_sql_off_and_raises_one_unclaimed_debt_after_restoring")
OWN_DEBT = ("tests/payments/test_cross_audit_owner_visibility_cx9_wp5.py::"
            "test_account_only_owner_keeps_exact_own_debt_history_across_switch_restore")
ORG_AUTHORITY = ("tests/organizations/test_authority_census_cx9_wp4r3b.py::"
                 "test_every_optional_module_keeps_global_governance_and_grants_without_mirroring")
INDEPENDENCE = ("tests/accounts/test_module_independence_census_cx9_wp4r3a.py::"
                "test_every_optional_module_cycle_preserves_core_identity_and_authority")
REGISTRY_GROUPS = "tests/makerspaces/test_module_registry_groups.py::test_only_mobile_and_membership_require_member_accounts"
UNCLAIMED = "tests/payments/test_unclaimed_when_rail_off.py::"
RAIL_SWITCH = "tests/payments/test_rail_switch_cx2.py::test_web_and_native_rail_off_refuse_without_touching_the_debt"

CELLS_B = {
    95: ("bookings", {
        "machines (time booking)": (MACHINE_TIME, "tests/bookings/test_switch_connected_policy_cx11b.py::"
                                    "test_machine_time_policy_preserves_an_existing_booking_and_restores_new_admission",
                                    "LINK:bookings>machines", "CAP:machines.time_booking>bookings"),
        "events": ("tests/events/test_event_hall_availability.py::test_events_off_reads_every_booking_as_ordinary",
                   "tests/events/test_venue_flow_223.py::test_venue_off_when_bookings_module_is_off",
                   "LINK:bookings>events", "LINK:events>bookings"),
        "membership included hours": (MONEY_HOURS, "tests/modules/test_offstate_facilities.py::"
                                      "test_bookings_works_when_membership_is_off", "LINK:bookings>membership"),
        "organization": ("tests/bookings/test_organization_booking_conditions_246.py::"
                         "test_both_routes_are_404_while_the_switch_is_off_and_nothing_is_booked",
                         "tests/organizations/test_hours_routes_cx11b_g4.py::test_organization_hours_read_retains_allowance_and_ledger"),
        "charges": ("tests/bookings/test_charge_connections_cx11b_g1.py::"
                    "test_booking_charge_seam_retains_debt_and_restores_each_independent_policy", CHARGE_SEAMS),
        "notifications/reminder worker": (
            "tests/operations/test_reminder_sweeper.py::test_module_off_skips_discovery_and_leaves_pending_rows",
            "tests/bookings/test_bk_d_reminder_review.py::test_email_only_gate_preserves_independently_enabled_reminder_inbox",
            "LINK:bookings>email"),
    }),
    102: ("devices", {
        "machines/machine_service": (SIGNED_VERBS, "tests/devices/test_watch_switch_recovery_cx5.py::"
                                     "test_watch_gate_dependencies_restore_the_same_watch_without_mutating_it_while_off",
                                     "CAP:machines.integrations>devices", "CAP:machines.integrations>machine_service"),
        "media child switches": ("tests/devices/test_artifact_kind_switches_cx11b_g3.py::"
                                 "test_sensitive_artifact_kind_is_hidden_off_and_same_bytes_return_on",
                                 "CAP:machines.integrations.video>devices", "CAP:machines.integrations.audio>devices"),
        "label-only devices without machines": ("tests/devices/test_cross_audit_protocol_conditions_cx9_wp2.py::"
                                                "test_label_only_enrollment_and_heartbeat_do_not_require_machine_modules",),
        "billing": ("tests/devices/test_printer_results.py::"
                    "test_auto_apply_debits_consumptions_and_authoritative_charge_exactly_once",
                    "CAP:machines.integrations.usage_billing>devices", "NOLINK:devices>payments"),
        "public TV consumers": ("tests/census/test_connections_census_D13_public.py::"
                                "test_public_tv_reads_remain_exact_with_devices_off",
                                "NOLINK:presence>devices", "LINK:operations>devices"),
    }),
    108: ("machine_service", {
        "machines": ("tests/modules/test_machine_service_without_machines.py::"
                     "test_global_printer_queue_lists_and_accepts_requests_without_machine_inventory",),
        "events": (EVENT_MACHINE + "test_tagging_is_refused_with_events_off_then_works_when_it_is_back_on",
                   "tests/machines/test_event_dependencies_cx11b_g2.py::"
                   "test_named_event_dependency_is_checked_before_any_creator_write_and_restores_links",
                   "LINK:machines>events"),
        "devices": ("tests/devices/test_watch_switch_recovery_cx5.py::"
                    "test_watch_gate_dependencies_restore_the_same_watch_without_mutating_it_while_off",),
        "membership (audience vs operator)": (OWNER_INTAKE, "tests/modules/test_offstate_machines.py::"
                                              "test_recommended_machine_service_intake_requires_membership_module",
                                              "LINK:machines>membership"),
        "charges/payments": ("tests/machines/test_quote_switch_money_cx5.py::"
                             "test_completion_without_online_rail_records_one_unclaimed_charge_capped_at_the_quote",
                             "tests/machines/test_quote_switch_money_cx5.py::"
                             "test_approved_prepay_quote_queues_free_if_charges_are_switched_off",
                             "CAP:payments.machines>payments"),
        "handover collection": ("tests/machines/test_switch_worker_policy_cx11b.py::"
                                "test_pay_before_pickup_off_allows_handover_on_requires_settlement_without_erasing_debt",
                                "tests/hardware_requests/test_collection_census_cx9_wp1r3b.py::"
                                "test_collection_restores_own_modules_and_is_independent_of_loan_switches"),
    }),
    115: ("machines", {
        "events": (EVENT_MACHINE + "test_per_event_report_needs_both_modules_and_comes_back_with_them_with_data_kept",
                   "tests/separability/test_release_0120_module_off.py::"
                   "test_workshop_machine_link_is_kept_off_and_restored_on_re_enable", "LINK:events>machines"),
        "bookings": (MACHINE_TIME, "LINK:bookings>machines"),
        "machine_service": ("tests/modules/test_machine_service_without_machines.py::"
                            "test_global_printer_queue_lists_and_accepts_requests_without_machine_inventory",),
        "devices": (SIGNED_VERBS,),
        "member accounts": ("NOLINK:machines>member_accounts", INDEPENDENCE),
        "charges": (CHARGE_SEAMS,),
        "organization reach": (ORG_AUTHORITY,),
    }),
    140: ("auth", {
        "staff login with membership/member_accounts/mobile off": (
            "tests/accounts/test_cross_audit_admission_cx9_wp4.py::"
            "test_browser_staff_authority_survives_optional_people_modules_removed_and_restored",
            "tests/account_split/test_p6_acceptance_gaps.py::"
            "test_staff_http_onboarding_and_first_password_change_with_optional_modules_off", INDEPENDENCE),
        "recovery": ("tests/integrations/test_cross_audit_mail_recovery_cx9_wp6.py::"
                     "test_account_proof_is_sent_with_email_off_and_its_secret_is_never_persisted", "LINK:accounts>email"),
        "delegated-authority consumers": ("tests/bookings/test_grant_discovery_queries.py::"
                                          "test_batched_discovery_rechecks_live_authority", ORG_AUTHORITY),
    }),
    146: ("member_accounts", {
        "membership/mobile prerequisites": (REGISTRY_GROUPS, "REQ:membership>member_accounts", "REQ:mobile>member_accounts"),
        "request/job/booking audience vs staff auth": (
            "tests/test_request_submit_requires_account.py::"
            "test_with_member_accounts_an_anonymous_submission_is_a_401_and_creates_nothing",
            "tests/modules/test_family_bookings_only.py::test_bookings_only_account_books_ahead_reads_own_history_and_cancels",
            "LINK:hardware_requests>member_accounts", "NOLINK:machines>member_accounts"),
        "external identity with accounts off": (
            OFFSTATE_IDENTITY + "test_member_accounts_off_refuses_phone_login_but_keeps_walk_ins_and_oidc",
            "tests/accounts/test_member_identity_p9.py::test_a_configured_oidc_provider_is_never_gated"),
    }),
    152: ("membership", {
        "member_accounts prerequisite": (REGISTRY_GROUPS, "REQ:membership>member_accounts"),
        "presence/waiver/term access": ("tests/presence/test_guard_m3.py::"
                                        "test_active_account_guard_keeps_identity_checks_without_requiring_membership",
                                        "tests/makerspaces/test_membership_offstate_http.py::"
                                        "test_publish_and_witness_waivers_remain_core_module_off",
                                        "tests/modules/test_combo_lapsed_borrowing.py::"
                                        "test_self_checkout_with_membership_uninstalled_still_needs_a_member_but_not_a_term"),
        "booking hours": (MONEY_HOURS,),
        "machines": (OWNER_INTAKE, "LINK:machines>membership"),
        "ledger debt visibility": (OWN_DEBT, "LINK:payments>membership"),
        "email": ("tests/modules/test_flow_audit_email_by_module.py::"
                  "test_email_off_records_a_skip_and_sends_nothing_without_raising",),
        "wallet/card consumers": ("tests/makerspaces/test_membership_offstate_http.py::"
                                  "test_card_issue_is_gated_even_with_a_valid_member", "LINK:card_designs>membership"),
    }),
    159: ("mobile", {
        "member_accounts prerequisite": (REGISTRY_GROUPS, "REQ:mobile>member_accounts"),
        "inbox independence of native push": ("tests/notifications/test_delivery_m1b.py::"
                                              "test_push_does_not_require_an_inbox_or_its_module",
                                              "LINK:notifications>feature:mobile.push"),
        "payments native sheet": (RAIL_SWITCH, OFFSTATE_IDENTITY + "test_mobile_off_refuses_a_new_device_grant_but_keeps_web_login"),
        "per-tenant origin targets": ("tests/machines/test_native_targets_cx11b_r5.py::"
                                      "test_native_object_targets_survive_switches_and_keep_foreign_selection_refused",),
    }),
    165: ("organizations", {
        "linked events/bookings/machines/membership off/on": (
            "tests/organizations/test_cross_audit_connections_cx9_wp4.py::"
            "test_linked_module_switches_preserve_global_governance_and_person_identity",
            "LINK:organizations>events", "LINK:organizations>bookings"),
        "warranty": ("tests/census/test_connections_census_D13_citation_edges.py::"
                     "test_organization_asset_warranty_survives_the_machine_warranty_switch_without_widening_reach",
                     "tests/organizations/test_org_warranty_reach.py::"
                     "test_org_inventory_authority_reaches_assets_but_never_machine_warranties",
                     "NA: warranty is not a module key; `machines.warranty` gates it (LINK:machines>feature:machines.warranty)"),
        "no extra identity conferred": ("tests/organizations/test_org_authority.py::"
                                        "test_org_action_reaches_every_linked_space_without_conferring_identity", ORG_AUTHORITY),
    }),
    176: ("tenancy", {
        "optional app tombstoned": ("tests/separability/test_tombstones.py::"
                                    "test_module_enabled_is_false_for_a_tombstoned_app_the_tenant_still_has_enabled",
                                    "tests/separability/test_tombstones.py::test_a_tombstoned_app_keeps_its_rows"),
        "PII key preparation before refusal": (
            "tests/events/test_preparation_refusals_r16_cx11a.py::test_upload_refusal_never_enters_key_preparation",
            "NA: decision 583 orders refusal BEFORE key preparation; the cited test pins that order"),
        "restore/import authority revalidation": (
            "tests/tenant_migration/test_import_brokerless_run.py::test_requester_authority_loss_is_terminal_and_not_retried",
            "tests/separability/test_equipment_context_edges_cx6.py::"
            "test_module_off_and_back_on_revalidates_preauthorization_without_deleting_context"),
    }),
    182: ("payments", {
        "every charge domain without the rail": (OFFSTATE_MONEY + "test_payments_off_still_records_the_debt_without_an_online_rail",
                                                 CHARGE_SEAMS, "LINK:payments>payments"),
        "own/platform gateways": ("tests/payments/test_money_switch_policies_cx11b_p2.py::"
                                  "test_online_policy_changes_new_debt_vendor_without_erasing_the_ledger",
                                  UNCLAIMED + "test_re_enabling_the_rail_and_checking_out_claims_the_debt_exactly_once"),
        "mobile": (RAIL_SWITCH,),
        "webhooks settling after module removal": (
            OFFSTATE_MONEY + "test_payments_off_still_lets_the_webhook_settle_an_existing_charge",
            "tests/payments_rail/test_cross_audit_provider_contract_cx9_wp5.py::"
            "test_capture_after_rail_removal_settles_or_flags_once_without_automatic_refund"),
    }),
    189: ("payments_ledger", {
        "every domain charging with rail absent": (CHARGE_SEAMS, "tests/modules/test_flow_audit_money_more_domains.py::"
                                                   "test_a_loan_late_fee_with_the_rail_uninstalled_runs_the_whole_offline_lifecycle"),
        "membership-off own debt": (OWN_DEBT,),
        "email-off reminders/documents": (
            "tests/payments/test_payment_reminders_p6.py::test_disabled_reminders_do_not_claim_or_send",
            "tests/billing_docs/test_r2_email.py::test_email_module_off_keeps_document_and_blocks_its_attachment",
            "LINK:payments>feature:billing.reminders"),
        "source tombstones": ("tests/payments/test_payment_survives_module_purge.py::test_a_module_purge_leaves_the_payment_alone",
                              "tests/tombstone/test_payments_removed_surfaces.py::test_every_ledger_route_still_resolves"),
    }),
    196: ("shop", {
        "events event_pickup": ("tests/shop/test_connected_switches_cx11b_p2.py::"
                                "test_event_pickup_policy_keeps_event_and_refuses_selection_off",
                                "tests/shop/test_move_event_pickup.py::test_events_module_off_lets_the_desk_move_the_pickup",
                                "LINK:shop>events", "CAP:shop.event_pickup>events"),
        "inventory consumable link": ("tests/shop/test_connected_switches_cx11b_p2.py::"
                                      "test_inventory_consumable_link_refuses_new_baskets_off_and_retains_one_stock_source",
                                      "LINK:inventory>shop"),
        "membership prices": ("tests/shop/test_policy_switches_cx11b_p2.py::"
                              "test_retained_catalogue_policies_change_the_real_quote_or_public_projection",
                              "NOLINK:shop>membership"),
        "notifications/charges/payments with existing debt payable": (
            "tests/shop/test_free_orders_and_limits_cx7.py::test_existing_paid_order_still_settles_offline_after_charges_are_off",
            "tests/modules/test_flow_audit_money_more_domains.py::"
            "test_an_online_shop_order_with_the_rail_uninstalled_runs_the_whole_offline_lifecycle",
            "NOLINK:shop>notifications", "CAP:payments.shop>payments"),
    }),
}
