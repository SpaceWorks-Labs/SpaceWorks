"""D13 link table: the reviewed set of behaviour links, and the proof for every link the generic case cannot see.

The three id lists are the census's DRIFT GUARD (`test_connections_census_D13.py`): they must equal what
`links_census_D13` discovers from the live registries and source. A new switch read, capability requirement
or module dependency fails the census until it is added here, and a removed one fails until it is deleted.

Every link is run by a generic both-directions case (`test_connections_census_D13_gates.py` /
`test_connections_census_D13_declared.py`). A gate link whose reading app owns NO optional module has no
switch of its own, so the generic case can only prove the upstream side; `GATE_PROOFS` names, for each such
link, the test (``path::function``, asserted to exist) that proves what the reading app does when the
upstream is off and back on, or an ``NA:`` reason when the link cannot change behaviour.
"""
REQUIRES_IDS = """
event_reimbursements>events membership>member_accounts mobile>member_accounts
""".split()
CAPABILITY_IDS = """
bookings.analytics>reports bookings.broadcasts>email bookings.broadcasts>notifications bookings.exports>reports
bookings.room_maintenance_reminders>notifications bookings.utilization_pdf>reports
events.approval_digest>notifications events.broadcasts>email events.broadcasts>notifications
events.crew_claims>event_reimbursements events.guest_passes>feature:membership.guest_passes
events.organization_sender>email events.staff_claims>event_reimbursements
inventory.maintenance_reminders>notifications inventory.notify_when_back>notifications loans.waitlist>notifications
machines.integrations.access>devices machines.integrations.access>machine_service
machines.integrations.artifacts>devices machines.integrations.artifacts>machine_service
machines.integrations.audio>devices machines.integrations.audio>machine_service
machines.integrations.audio_recording>devices machines.integrations.audio_recording>machine_service
machines.integrations.detections>devices machines.integrations.detections>machine_service
machines.integrations.diagnostics>devices machines.integrations.diagnostics>machine_service
machines.integrations.kiosk>devices machines.integrations.kiosk>machine_service
machines.integrations.offline_cache>devices machines.integrations.offline_cache>machine_service
machines.integrations.recording>devices machines.integrations.recording>machine_service
machines.integrations.talk>devices machines.integrations.talk>machine_service
machines.integrations.telemetry_history>devices machines.integrations.telemetry_history>machine_service
machines.integrations.usage_billing>devices machines.integrations.usage_billing>machine_service
machines.integrations.video>devices machines.integrations.video>machine_service machines.integrations>devices
machines.integrations>machine_service machines.structured_intake>machines machines.time_booking>bookings
maintenance.reminders>notifications membership.broadcasts>notifications membership.insights>reports
membership.monthly_summary>reports membership.register_tools>reports
notifications.delegated_recipients>notifications payments.bookings>payments
payments.donations>feature:finance.donations payments.events>payments payments.machines>machine_service
payments.machines>payments payments.membership>payments payments.shop>payments reports.event_exports>events
reports.event_pdf>events shop.event_pickup>events shop.tax>feature:billing.tax
""".split()
GATE_IDS = """
accounts>email accounts>events accounts>feature:membership.self_service admin_api>asset_units admin_api>bookings
admin_api>email admin_api>events admin_api>feature:events.organization_audience admin_api>feature:events.saved_views
admin_api>feature:loans.kit_checklist admin_api>feature:machines.maintenance admin_api>feature:machines.sessions
admin_api>feature:membership.auto_renew
admin_api>feature:membership.guest_passes admin_api>feature:safety.incidents admin_api>machine_service
admin_api>machines admin_api>membership admin_api>payments admin_api>presence admin_api>public_inventory
admin_api>request_workflow admin_api>shop bookings>email bookings>events bookings>feature:bookings.room_maintenance
bookings>feature:loans.enabled bookings>feature:machines.maintenance bookings>feature:machines.time_booking
bookings>machines bookings>membership bookings>reports bookings>request_workflow boxes>asset_units boxes>containers
boxes>feature:loans.kit_checklist boxes>staff_admin card_designs>events card_designs>feature:events.wallet_passes
card_designs>feature:membership.wallet_passes card_designs>membership data_export>feature:membership.self_export
data_export>member_accounts data_export>membership event_reimbursements>events
event_reimbursements>feature:events.crew_claims event_reimbursements>feature:events.staff_claims
events>bookings events>email events>event_reimbursements
events>feature:billing.reminders events>feature:bookings.staff_tools events>feature:loans.enabled
events>feature:maintenance.calendar_feed events>feature:membership.guest_passes events>machines
events>member_accounts events>membership events>public_inventory events>reports
events>request_workflow hardware_requests>bookings hardware_requests>containers hardware_requests>events
hardware_requests>feature:loans.enabled hardware_requests>feature:loans.kit_checklist
hardware_requests>member_accounts hardware_requests>membership hardware_requests>presence
hardware_requests>public_inventory
integrations>events integrations>feature:inventory.notify_when_back integrations>feature:mobile.push
integrations>feature:mobile.watch_actions integrations>feature:notifications.digests
integrations>feature:notifications.inbox_snooze integrations>feature:notifications.member_inbox
integrations>feature:notifications.member_preferences integrations>feature:notifications.quiet_hours
integrations>notifications inventory>bookings inventory>bulk_import inventory>events inventory>feature:loans.enabled
inventory>feature:loans.limits inventory>feature:shop.online inventory>machine_service inventory>machines
inventory>membership inventory>presence inventory>request_workflow inventory>shop inventory>staff_admin
machines>events machines>feature:machines.warranty machines>feature:membership.quizzes machines>membership
machines>presence machines>reports
maintenance>bookings maintenance>feature:maintenance.calendar_feed maintenance>feature:maintenance.meters
maintenance>machines
maintenance>telegram makerspaces>analytics makerspaces>bookings makerspaces>events makerspaces>feature:events.crew
makerspaces>feature:loans.enabled makerspaces>feature:loans.renewals makerspaces>feature:packs.import
makerspaces>machine_service makerspaces>machines makerspaces>member_accounts makerspaces>mobile
makerspaces>notifications makerspaces>presence makerspaces>public_inventory makerspaces>request_workflow
managed_hosting>notifications notifications>email notifications>feature:membership.broadcasts
notifications>feature:mobile.push notifications>machines notifications>membership notifications>sms
notifications>whatsapp operations>asset_units operations>bookings operations>devices operations>email
operations>events operations>feature:bookings.checkin operations>feature:bookings.room_maintenance
operations>feature:inventory.self_checkout operations>feature:inventory.tobuy
operations>feature:inventory.warranty operations>feature:loans.enabled
operations>feature:machines.maintenance operations>feature:machines.sessions operations>feature:machines.tobuy
operations>feature:machines.warranty operations>feature:membership.grouping_scoped_staff
operations>feature:membership.guest_passes operations>feature:membership.unit_scoped_staff
operations>feature:membership.volunteer_credit operations>guest_handover operations>machine_service
operations>machines operations>member_accounts operations>membership operations>mobile operations>notifications
operations>payments operations>public_inventory operations>qr_management operations>request_workflow
operations>scanner operations>shop operations>staff_admin organizations>bookings organizations>events
organizations>public_inventory payments>bookings payments>event_reimbursements payments>events
payments>feature:billing.reminders payments>feature:events.refund_cancels_tickets payments>feature:events.venue_fees
payments>feature:loans.fee_waivers payments>feature:payments.enabled payments>membership payments>notifications
payments>payments presence>bookings presence>events presence>feature:machines.time_booking
presence>machines procurement>machine_service
procurement>machines procurement>staff_admin separability>bookings separability>events shop>events
tenant_migration>feature:events.offline_checkin tenant_migration>feature:inventory.kiosk
tenant_migration>feature:inventory.self_checkout tenant_migration>feature:loans.enabled
tenant_migration>feature:loans.renewals tenant_migration>feature:loans.waitlist
tenant_migration>feature:loans.withdrawals tenant_migration>machines tenant_migration>request_workflow
warranty>staff_admin
""".split()

CORE_NA = ("NA: the upstream is a core module with no off state; the generic case asserts the exact "
           "core-module uninstall refusal, so this read can never change behaviour")
D13_EDGES = "tests/census/test_connections_census_D13_edges.py::"
CHARGE_SEAMS = ("tests/payments/test_charge_seams_cx11b_p2.py::"
                "test_charge_seam_attempts_no_sql_off_and_raises_one_unclaimed_debt_after_restoring",
                "tests/modules/test_offstate_money.py::test_payments_off_still_records_the_debt_without_an_online_rail")
QR_CONSUMERS = ("tests/inventory/test_qr_census_cx9_wp1r3c.py::"
                "test_each_qr_operation_survives_optional_consumer_removal_and_restore")
CARD_SWITCHES = ("tests/card_designs/test_card_switch_gaps_cx11a.py::"
                 "test_card_switch_refuses_off_without_dml_and_restores_real_holder_surface",)
SUBJECT_EXPORT = ("tests/data_export/test_subject_access.py::test_module_and_feature_off_return_400_and_create_nothing",
                  "tests/data_export/test_subject_lifecycle_edges_cx6.py::"
                  "test_available_subject_export_survives_switch_off_and_is_readable_on_again",
                  "tests/data_export/test_subject_lifecycle_edges_cx6.py::"
                  "test_queued_job_rechecks_access_and_replay_does_not_duplicate_failure")
ORG_LINKED = ("tests/organizations/test_cross_audit_connections_cx9_wp4.py::"
              "test_linked_module_switches_preserve_global_governance_and_person_identity",)
EQUIPMENT_CONTEXT = ("tests/separability/test_equipment_context_edges_cx6.py::"
                     "test_module_off_and_back_on_revalidates_preauthorization_without_deleting_context",)
PROCUREMENT = ("tests/procurement/test_stock_routes_cx11b_g2.py::test_stock_handoff_changes_the_exact_subject_after_restore",)
LINKED_FINANCE = ("tests/payments/test_event_linked_finance_item08.py::test_sections_follow_their_module_and_capability",)

GATE_PROOFS = {
    "boxes>asset_units": (QR_CONSUMERS, "tests/scope_hardening/test_batch4_0120.py::"
                          "test_external_qr_asset_targets_need_asset_units_but_products_do_not"),
    "boxes>containers": (QR_CONSUMERS, "tests/modules/test_combo_handover_pins.py::"
                         "test_direct_handout_box_scan_still_sets_container_with_containers_off"),
    "boxes>feature:loans.kit_checklist": (
        "tests/hardware_requests/test_loan_policy_switches_cx11b_p1.py::"
        "test_kit_checklist_policy_hides_and_restores_the_same_required_components",
        "tests/test_kit_checklists.py::test_outstanding_kit_stays_checkable_after_feature_disabled"),
    "boxes>staff_admin": (CORE_NA,),
    "card_designs>events": CARD_SWITCHES,
    "card_designs>feature:events.wallet_passes": CARD_SWITCHES,
    "card_designs>feature:membership.wallet_passes": (
        *CARD_SWITCHES, "tests/modules/test_decision_329_wallet.py::test_switched_off_a_revoked_card_still_voids_its_pass"),
    "card_designs>membership": (
        "tests/makerspaces/test_membership_offstate_http.py::test_card_issue_is_gated_even_with_a_valid_member",
        "tests/makerspaces/test_membership_gating_a7_end_to_end.py::"
        "test_member_card_reissue_revoke_and_print_are_gated_like_issue"),
    "data_export>feature:membership.self_export": SUBJECT_EXPORT,
    "data_export>member_accounts": SUBJECT_EXPORT,
    "data_export>membership": SUBJECT_EXPORT,
    "maintenance>bookings": ("tests/maintenance/test_directory_subject_routes_cx11b_g3.py::"
                             "test_subject_schedule_effect_standing_and_switch",),
    "maintenance>feature:maintenance.calendar_feed": (
        "tests/maintenance/test_meter_feed_switches_cx11b_p1.py::"
        "test_maintenance_feed_switch_retains_issued_token_and_seeded_schedule",),
    "maintenance>feature:maintenance.meters": (
        "tests/maintenance/test_meter_feed_switches_cx11b_p1.py::"
        "test_meter_policy_off_hides_due_state_and_restores_same_immutable_usage",
        "tests/maintenance/test_meter_route_dependencies_cx11b_g3.py::test_meter_policy_route_effect_no_write_and_restoration"),
    "maintenance>machines": ("tests/census/test_connections_census_D13_r14_readers.py::"
                             "test_direct_reader_reads_its_switch_both_ways",),
    "maintenance>telegram": ("tests/maintenance/test_repair_connected_policy_cx11b_g3.py::"
                             "test_dispatch_records_channel_off_failure_and_restored_send",),
    "managed_hosting>notifications": (D13_EDGES + "test_platform_limit_notice_follows_the_notifications_module_both_ways",),
    "organizations>bookings": ("tests/bookings/test_organization_booking_conditions_246.py::"
                               "test_both_routes_are_404_while_the_switch_is_off_and_nothing_is_booked", *ORG_LINKED),
    "organizations>events": ("tests/organizations/test_area_event_switch_contract.py::"
                             "test_organization_event_catalogue_off_on_restores_rows_and_exact_payload", *ORG_LINKED),
    "organizations>public_inventory": ("NA: the read is `module_available('public_inventory')` (deployment tombstone of a "
                                       "core app); a tenant cannot switch it, and core apps are never tombstoned",),
    "payments>bookings": (*CHARGE_SEAMS, *LINKED_FINANCE),
    "payments>event_reimbursements": LINKED_FINANCE,
    "payments>events": (*CHARGE_SEAMS, *LINKED_FINANCE),
    "payments>feature:billing.reminders": (
        "tests/payments/test_billing_policy_switches_cx11b_p2.py::"
        "test_reminder_discovery_is_empty_off_and_restores_same_due_debt",
        "tests/payments/test_payment_reminders_p6.py::test_disabled_reminders_do_not_claim_or_send"),
    "payments>feature:events.refund_cancels_tickets": (
        "tests/events/test_ticketing_switch_policies_cx11a.py::"
        "test_refund_ticket_cancellation_policy_refuses_off_and_restores_same_ledger_subject",),
    "payments>feature:events.venue_fees": ("tests/events/test_event_switch_gap_routes_cx11a.py::"
                                           "test_event_switch_refuses_before_dml_and_restores_seeded_surface",),
    "payments>feature:loans.fee_waivers": ("tests/hardware_requests/test_fee_waiver_switch_cx11b_p1.py::"
                                           "test_fee_waiver_tools_restore_existing_entitlement_with_optional_rail",),
    "payments>feature:payments.enabled": (
        "tests/payments/test_unclaimed_when_rail_off.py::"
        "test_each_switched_off_clause_with_saved_credentials_raises_an_unclaimed_debt",
        "tests/payments/test_money_switch_policies_cx11b_p2.py::"
        "test_online_policy_changes_new_debt_vendor_without_erasing_the_ledger"),
    "payments>membership": ("tests/payments/test_rejoin_admission_access.py::"
                            "test_rejoin_money_exception_preserves_account_tenant_and_module_gates",),
    "payments>notifications": ("tests/census/test_connections_census_D13_unbooked_money.py::"
                               "test_unbooked_money_goes_to_the_operator_while_the_notifications_module_is_off",),
    "payments>payments": (
        "tests/payments/test_unclaimed_when_rail_off.py::"
        "test_re_enabling_the_rail_and_checking_out_claims_the_debt_exactly_once",
        "tests/modules/test_offstate_money.py::test_payments_off_still_lets_the_webhook_settle_an_existing_charge",
        "tests/modules/test_offstate_money.py::test_payments_off_still_lets_staff_record_offline_money"),
    "procurement>machine_service": PROCUREMENT,
    "procurement>machines": PROCUREMENT,
    "procurement>staff_admin": (CORE_NA,),
    "separability>bookings": EQUIPMENT_CONTEXT,
    "separability>events": (*EQUIPMENT_CONTEXT, "tests/events/test_event_hall_availability.py::"
                            "test_events_off_reads_every_booking_as_ordinary"),
    "warranty>staff_admin": (CORE_NA,),
}


def _parse(kind, ids):
    return [(kind, *entry.split(">", 1)) for entry in ids]


from tests.census.link_additions_census_D13 import ADDITIONAL_GATE_IDS, LOCKED_GATE_READS

GATE_PROOFS.update({f"tenant_migration>{key}": (proof,) for (_, _, key), proof in LOCKED_GATE_READS.items()})
GATE_PROOFS.update({
    f"tenant_migration>{key}": (
        "tests/census/test_connections_census_D13_station_admission.py::"
        "test_station_pin_fence_admission_conceals_the_lock_when_the_capability_is_off",
    )
    for key in ("feature:events.offline_checkin", "feature:inventory.kiosk")
})
GATE_PROOFS.update({
    f"tenant_migration>{key}": (
        "tests/census/test_connections_census_D13_locked_loans.py::"
        "test_locked_loan_commands_hide_the_fence_when_the_lending_switch_is_off",
    )
    for key in ("feature:inventory.self_checkout", "feature:loans.enabled", "feature:loans.renewals",
                "feature:loans.waitlist", "feature:loans.withdrawals", "request_workflow")
})
GATE_PROOFS["tenant_migration>machines"] = (
    "tests/census/test_connections_census_D13_locked_inventory.py::"
    "test_locked_inventory_and_machine_writes_hide_the_fence_when_the_module_is_off",
)

REQUIRES_LINKS = _parse("requires", REQUIRES_IDS)
CAPABILITY_LINKS = _parse("capability", CAPABILITY_IDS)
GENERIC_GATE_LINKS = _parse("gate", GATE_IDS + ADDITIONAL_GATE_IDS)
TABLE_LINKS = frozenset(REQUIRES_LINKS + CAPABILITY_LINKS + GENERIC_GATE_LINKS)
