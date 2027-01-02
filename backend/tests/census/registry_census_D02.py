"""Reviewable operation-to-behavior join. Coverage debt is never an exemption."""
import ast
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).parent


@dataclass(frozen=True)
class Proof:
    file: str
    replay: str
    conflict: str
    mounts: tuple
    defect: str = ""


PROOFS = {
    "apps.admin_api.views_machine_service_actions.MachineServiceReprintView:POST": Proof(
        "test_staff_replay_commands_census_D02.py", "test_reprint_replays_one_child_and_refuses_another_authorized_source",
        "test_reprint_replays_one_child_and_refuses_another_authorized_source", ("admin-machine-service-request-reprint",)),
    "apps.admin_api.views_membership_desk.MembershipExtendView:POST": Proof(
        "test_staff_replay_commands_census_D02.py", "test_membership_extension_replays_original_end_and_refuses_changed_days",
        "test_membership_extension_replays_original_end_and_refuses_changed_days", ("admin-membership-extend",)),
    "apps.card_designs.views_print_face.MemberCardPrintFaceView:POST": Proof(
        "test_staff_replay_commands_census_D02.py", "test_card_print_replay_records_one_batch_and_refuses_another_card",
        "test_card_print_replay_records_one_batch_and_refuses_another_card", ("admin-member-card-print-face",)),
    "apps.card_designs.views_staff_card_output.StaffCardPrintFaceView:POST": Proof(
        "test_staff_replay_commands_census_D02.py", "test_card_print_replay_records_one_batch_and_refuses_another_card",
        "test_card_print_replay_records_one_batch_and_refuses_another_card", ("admin-staff-card-print-face",)),
    "apps.forms_quiz.views_member.MemberAttemptsView:POST": Proof(
        "test_account_replay_commands_census_D02.py", "test_quiz_attempt_replays_one_grade_and_refuses_changed_answers",
        "test_quiz_attempt_replays_one_grade_and_refuses_changed_answers", ("member-quiz-attempts",)),
    "apps.organizations.views_admin.OrganizationInvitationListCreateView:POST": Proof(
        "test_account_replay_commands_census_D02.py",
        "test_organization_invitation_replays_without_redisclosing_token_and_refuses_changed_expiry",
        "test_organization_invitation_replays_without_redisclosing_token_and_refuses_changed_expiry",
        ("admin-organization-invitations",)),
    "apps.payments.donations.views_public.PledgeCreateView:POST": Proof(
        "test_account_replay_commands_census_D02.py", "test_public_pledge_replays_one_schedule_and_refuses_changed_amount",
        "test_public_pledge_replays_one_schedule_and_refuses_changed_amount", ("public-donation-pledges",)),
    "apps.managed_hosting.views_platform.InvoiceListCreateView:POST": Proof(
        "test_platform_replay_commands_census_D02.py", "test_platform_invoice_replays_the_first_number_and_issued_notice",
        "test_platform_invoice_replays_the_first_number_and_issued_notice", ("admin-platform-hosting-invoices",)),
    "apps.space_controls.views_announcements.AnnouncementListCreateView:POST": Proof(
        "test_platform_replay_commands_census_D02.py", "test_platform_announcement_replays_one_start_and_refuses_changed_body",
        "test_platform_announcement_replays_one_start_and_refuses_changed_body", ("admin-platform-announcements",)),
    "apps.events.views_admin_event_list.EventListCreateView:POST": Proof(
        "test_create_and_refund_census_D02.py", "test_event_draft_replay_keeps_the_first_draft_and_refuses_changed_title",
        "test_event_draft_replay_keeps_the_first_draft_and_refuses_changed_title", ("admin-event-list-create",)),
    "apps.payments.views_refunds.PaymentRefundView:POST": Proof(
        "test_create_and_refund_census_D02.py", "test_online_refund_replay_keeps_one_provider_refund_and_refuses_changed_amount",
        "test_online_refund_replay_keeps_one_provider_refund_and_refuses_changed_amount", ("payment-reconciliation-refund",)),
    "apps.hardware_requests.public_request_views.RequestSubmitView:POST": Proof(
        "test_public_submissions_census_D02.py", "test_public_loan_replay_keeps_one_request_and_refuses_changed_quantity",
        "test_public_loan_replay_keeps_one_request_and_refuses_changed_quantity", ("request-submit",)),
    "apps.machines.views_jobs.PublicJobSubmitView:POST": Proof(
        "test_public_submissions_census_D02.py", "test_machine_intake_replay_keeps_one_job_and_refuses_changed_title",
        "test_machine_intake_replay_keeps_one_job_and_refuses_changed_title", ("public-machine-job-submit",)),
    "apps.machines.views_public_printer_service.PublicPrinterRequestView:POST": Proof(
        "test_public_submissions_census_D02.py", "test_machine_intake_replay_keeps_one_job_and_refuses_changed_title",
        "test_machine_intake_replay_keeps_one_job_and_refuses_changed_title", ("public-printer-service-request",)),
    "apps.machines.views_public_service.PublicMachineServiceSubmitView:POST": Proof(
        "test_public_submissions_census_D02.py", "test_machine_intake_replay_keeps_one_job_and_refuses_changed_title",
        "test_machine_intake_replay_keeps_one_job_and_refuses_changed_title", ("public-machine-service-request-submit",)),
    "apps.procurement.views_items.ToBuyListCreateView:POST": Proof(
        "test_procurement_census_D02.py", "test_procurement_replay_preserves_one_draft_and_refuses_changed_quantity",
        "test_procurement_replay_preserves_one_draft_and_refuses_changed_quantity", ("to-buy-list",)),
    "apps.devices.views_adapter_admin_more.AdapterWatchSnapshotView:POST": Proof(
        "test_device_media_census_D02.py", "test_snapshot_replay_keeps_one_command_and_refuses_a_different_watch",
        "test_snapshot_replay_keeps_one_command_and_refuses_a_different_watch", ("admin-adapter-watch-snapshot",)),
    "apps.devices.views_adapter_more.AdapterMediaRecordingView:POST": Proof(
        "test_device_media_census_D02.py", "test_signed_recording_allows_only_one_reservation_per_watch",
        "test_signed_recording_allows_only_one_reservation_per_watch", ("device-adapter-media-recording",)),
    "apps.admin_api.views_community_volunteer.VolunteerHoursListView:POST": Proof(
        "test_staff_service_replays_census_D02.py", "test_staff_volunteer_hours_replay_one_approved_entry_and_refuse_changed_minutes",
        "test_staff_volunteer_hours_replay_one_approved_entry_and_refuse_changed_minutes", ("admin-volunteer-hours",)),
    "apps.presence.views_display_admin.DisplayProvisionView:POST": Proof(
        "test_staff_service_replays_census_D02.py", "test_display_provision_replays_the_same_link_and_refuses_changed_name",
        "test_display_provision_replays_the_same_link_and_refuses_changed_name", ("admin-presence-display-link",)),
    "apps.operations.views_qr_batches.AssetGenerateView:POST": Proof(
        "test_asset_generation_census_D02.py", "test_asset_generation_replays_one_unit_and_refuses_changed_count",
        "test_asset_generation_replays_one_unit_and_refuses_changed_count", ("asset-generate",)),
    "apps.hardware_requests.direct_loan_views.DirectLoanListCreateView:POST": Proof(
        "test_direct_loans_census_D02.py", "test_direct_issue_replays_one_loan_and_rejects_changed_quantity",
        "test_direct_issue_replays_one_loan_and_rejects_changed_quantity", ("direct-loans",)),
    "apps.hardware_requests.direct_loan_views.DirectLoanReturnView:POST": Proof(
        "test_direct_loans_census_D02.py", "test_direct_return_replays_one_receipt_and_rejects_changed_notes",
        "test_direct_return_replays_one_receipt_and_rejects_changed_notes", ("direct-loan-return",)),
    "apps.hardware_requests.renewal_views.MemberLoanRenewView:POST": Proof(
        "test_loan_renewal_census_D02.py", "test_loan_renewal_replays_one_audit_receipt_and_rejects_changed_body",
        "test_loan_renewal_replays_one_audit_receipt_and_rejects_changed_body", ("member-loan-renew",)),
    "apps.hardware_requests.renewal_views.StaffLoanRenewView:POST": Proof(
        "test_loan_renewal_census_D02.py", "test_loan_renewal_replays_one_audit_receipt_and_rejects_changed_body",
        "test_loan_renewal_replays_one_audit_receipt_and_rejects_changed_body", ("staff-loan-renew",)),
    "apps.devices.views_shelf.ShelfCheckListView:POST": Proof(
        "test_shelf_check_census_D02.py", "test_shelf_check_replays_the_findings_and_refuses_a_changed_note",
        "test_shelf_check_replays_the_findings_and_refuses_a_changed_note", ("admin-shelf-checks",)),
    "apps.shop.views_staff_catalogue.ShopVariantStockView:POST": Proof(
        "test_shop_census_D02.py", "test_stock_restock_replays_one_movement_and_refuses_changed_quantity",
        "test_stock_restock_replays_one_movement_and_refuses_changed_quantity", ("admin-shop-variant-stock",)),
    "apps.shop.views_staff_orders.ShopOrderReturnView:POST": Proof(
        "test_shop_census_D02.py", "test_shop_return_replays_one_refund_case_and_refuses_changed_disposition",
        "test_shop_return_replays_one_refund_case_and_refuses_changed_disposition", ("admin-shop-order-returns",)),
    "apps.events.views_ticketing_claims.MemberSeriesPassView:POST": Proof(
        "test_ticket_sales_census_D02.py", "test_pass_purchase_replays_one_order_and_keeps_one_registration_per_occurrence",
        "test_pass_purchase_replays_one_order_and_keeps_one_registration_per_occurrence", ("member-series-passes",)),
    "apps.events.views_ticketing_claims.TicketTypeChangeView:POST": Proof(
        "test_ticket_sales_census_D02.py", "test_ticket_type_change_replays_one_switch_and_refuses_a_different_target",
        "test_ticket_type_change_replays_one_switch_and_refuses_a_different_target", ("member-ticket-change-type",)),
    "apps.bookings.views_admin_booking_list.SpaceBookingListView:POST": Proof(
        "test_booking_submissions_census_D02.py", "test_booking_submission_replays_one_receipt_and_refuses_changed_time",
        "test_booking_submission_replays_one_receipt_and_refuses_changed_time", ("admin-space-booking-list",)),
    "apps.bookings.views_public.PublicBookingSubmissionView:POST": Proof(
        "test_booking_submissions_census_D02.py", "test_booking_submission_replays_one_receipt_and_refuses_changed_time",
        "test_booking_submission_replays_one_receipt_and_refuses_changed_time", ("public-booking-submit",)),
    "apps.bookings.views_recurrence.StaffRecurringBookingView:POST": Proof(
        "test_booking_submissions_census_D02.py", "test_booking_submission_replays_one_receipt_and_refuses_changed_time",
        "test_booking_submission_replays_one_receipt_and_refuses_changed_time", ("admin-recurring-bookings",)),
    "apps.bookings.views_staff_tools.BookingCloneView:POST": Proof(
        "test_booking_submissions_census_D02.py", "test_room_clone_replays_the_private_copy_and_refuses_changed_rule_selection",
        "test_room_clone_replays_the_private_copy_and_refuses_changed_rule_selection", ("admin-bookable-space-clone",)),
    "apps.apiclients.views_tokens.AccessTokenListCreateView:POST": Proof(
        "test_person_tokens_census_D02.py", "test_token_key_cannot_repeat_the_secret_or_create_a_different_token",
        "test_token_key_cannot_repeat_the_secret_or_create_a_different_token", ("auth-access-tokens",)),
    "apps.payments.views_refunds_offline.PaymentOfflineRefundView:POST": Proof(
        "test_cash_refund_census_D02.py", "test_cash_refund_replays_the_receipt_and_changed_amount_conflicts",
        "test_cash_refund_replays_the_receipt_and_changed_amount_conflicts", ("payment-reconciliation-refund-offline",)),
    "apps.payments.views_refunds_offline.PaymentDepositReleaseView:POST": Proof(
        "test_cash_refund_census_D02.py", "test_cash_refund_replays_the_receipt_and_changed_amount_conflicts",
        "test_cash_refund_replays_the_receipt_and_changed_amount_conflicts", ("payment-deposit-release",)),
    "apps.events.contributions.views_sponsor_management.SponsorListView:POST": Proof(
        "test_factory_census_D02.py", "test_sponsor_command_replay_and_changed_intent",
        "test_sponsor_command_replay_and_changed_intent", ("events-programme-admin-sponsors-list",)),
    "apps.events.contributions.views_sponsor_management.SponsorDetailView:PATCH": Proof(
        "test_factory_census_D02.py", "test_sponsor_command_replay_and_changed_intent",
        "test_sponsor_command_replay_and_changed_intent", ("events-programme-admin-sponsors-detail",)),
    "apps.events.contributions.views_sponsor_management.SponsorDetailView:DELETE": Proof(
        "test_factory_census_D02.py", "test_sponsor_command_replay_and_changed_intent",
        "test_sponsor_command_replay_and_changed_intent", ("events-programme-admin-sponsors-detail",)),
    "apps.maintenance.repairs.views_member.MemberIssueListView:POST": Proof(
        "test_factory_census_D02.py", "test_member_issue_report_replay_and_changed_description",
        "test_member_issue_report_replay_and_changed_description", ("member-issues",)),
    "apps.events.staged_forms.views_member.StageDraftView:POST": Proof("test_stage_draft_census_D02.py",
        "test_stage_draft_identical_retry_preserves_the_first_status_and_effects",
        "test_stage_draft_changed_version_under_the_same_key_is_a_typed_conflict",
        ("member-event-stage-draft",), "CENSUS-D02-20"),
    "apps.devices.views_adapter.AdapterEventsView:POST": Proof("test_adapter_census_D02.py",
        "test_same_operation_has_one_effect_and_the_documented_duplicate_result",
        "test_changed_body_under_the_same_operation_is_a_typed_conflict", ("device-adapter-events",), "CENSUS-D02-1"),
    "apps.devices.views_adapter.AdapterUsageLogView:POST": Proof("test_adapter_census_D02.py",
        "test_same_operation_has_one_effect_and_the_documented_duplicate_result",
        "test_changed_body_under_the_same_operation_is_a_typed_conflict", ("device-adapter-usage",), "CENSUS-D02-2"),
    "apps.shop.views_public.PublicShopOrderView:POST": Proof("test_shop_census_D02.py",
        "test_order_retry_preserves_the_first_response_and_every_effect",
        "test_reused_order_key_refuses_changed_intent_without_writes", ("public-shop-orders",), "CENSUS-D02-3"),
    "apps.events.views_badge_prints.EventBadgeReceiptsView:POST": Proof("test_events_census_D02.py",
        "test_badge_receipt_retry_returns_duplicate_and_changes_no_rows",
        "test_badge_receipt_same_key_with_changed_stock_is_refused", ("admin-event-badge-print-receipts",), "CENSUS-D02-4"),
    "apps.events.views_short_links_admin.EventShortLinkView:POST": Proof("test_events_census_D02.py",
        "test_short_link_replay_returns_existing_code_and_exactly_one_audit", "", ("admin-event-short-link",)),
    "apps.events.credentials.views.CredentialRotateView:POST": Proof("test_events_census_D02.py",
        "test_credential_replay_and_changed_version_have_exact_results",
        "test_credential_replay_and_changed_version_have_exact_results", ("events-programme-admin-registrations-credential-rotate",)),
    "apps.events.credentials.views.CredentialRevokeView:POST": Proof("test_events_census_D02.py",
        "test_credential_replay_and_changed_version_have_exact_results",
        "test_credential_replay_and_changed_version_have_exact_results", ("events-programme-admin-registrations-credential-revoke",)),
    "apps.makerspaces.views_community_member.GuardianConsentSignView:POST": Proof("test_guardian_census_D02.py",
        "test_signature_retry_returns_the_same_row_and_audits_once",
        "test_signature_key_cannot_be_reused_for_a_changed_signature", ("member-guardian-consent-sign",), "CENSUS-D02-5"),
    "apps.admin_api.views_community_minors.MinorConsentRecordView:POST": Proof("test_guardian_census_D02.py",
        "test_signature_retry_returns_the_same_row_and_audits_once",
        "test_signature_key_cannot_be_reused_for_a_changed_signature", ("admin-minor-consent-record",), "CENSUS-D02-5"),
    "apps.admin_api.views_guest_passes.GuestPassListView:POST": Proof("test_guest_passes_census_D02.py",
        "test_guest_pass_replay_has_one_permit_one_optional_debt_and_one_issue_audit",
        "test_guest_pass_operation_id_cannot_hide_a_changed_pass_day", ("admin-guest-passes",), "CENSUS-D02-7"),
    "apps.admin_api.views_guest_passes.GuestPassDeskSaleView:POST": Proof("test_guest_passes_census_D02.py",
        "test_guest_pass_replay_has_one_permit_one_optional_debt_and_one_issue_audit",
        "test_guest_pass_operation_id_cannot_hide_a_changed_pass_day", ("admin-guest-pass-sale",), "CENSUS-D02-7"),
    "apps.makerspaces.views_guest_passes.DayPassPurchaseView:POST": Proof("test_guest_passes_census_D02.py",
        "test_guest_pass_replay_has_one_permit_one_optional_debt_and_one_issue_audit",
        "test_guest_pass_operation_id_cannot_hide_a_changed_pass_day", ("member-day-pass-purchase",), "CENSUS-D02-7"),
    "apps.payments.views.StripeWebhookView:POST": Proof("test_webhooks_census_D02.py",
        "test_stripe_redelivery_is_an_exact_noop_after_one_real_settlement", "", ("stripe-webhook",)),
    "apps.payments.views.RazorpayWebhookView:POST": Proof("test_webhooks_census_D02.py",
        "test_razorpay_redelivery_is_an_exact_noop_after_one_real_settlement", "", ("razorpay-webhook",)),
    "apps.integrations.views_bounce.BounceWebhookView:POST": Proof("test_webhooks_census_D02.py",
        "test_email_provider_event_redelivery_does_not_duplicate_suppression_or_audit", "", ("email-bounce-webhook",)),
    "apps.integrations.views.TelegramWebhookView:POST": Proof("test_webhooks_census_D02.py",
        "test_telegram_callback_redelivery_remains_inert", "", ("telegram-webhook",), "CENSUS-D02-6"),
    "apps.integrations.views_messaging_webhooks.TwilioMessagingWebhookView:POST": Proof("test_messaging_census_D02.py",
        "test_status_redelivery_preserves_one_delivery_observation_and_receipt", "", (
            "messaging-twilio-platform-status", "messaging-twilio-status",
            "messaging-twilio-platform-inbound", "messaging-twilio-inbound")),
    "apps.integrations.views_messaging_webhooks.MetaMessagingWebhookView:POST": Proof("test_messaging_census_D02.py",
        "test_status_redelivery_preserves_one_delivery_observation_and_receipt", "", ("messaging-meta-platform", "messaging-meta")),
    "apps.events.hackathons.views_team_commands.CancelView:POST": Proof("test_team_replay_census_D02.py",
        "test_team_cancel_and_leave_retry_replays_the_first_result",
        "test_team_cancel_and_leave_retry_replays_the_first_result", ("events-programme-member-team-cancel",), "CENSUS-D02-9 fixed in CX11a pass 41"),
    "apps.events.hackathons.views_team_commands.LeaveView:POST": Proof("test_team_replay_census_D02.py",
        "test_team_cancel_and_leave_retry_replays_the_first_result",
        "test_team_cancel_and_leave_retry_replays_the_first_result", ("events-programme-member-teams-leave",), "CENSUS-D02-9 fixed in CX11a pass 41"),
    # Round 7 (decision 586): signed device writers, each with its code-derived replay promise.
    "apps.devices.views_labels.LabelResultView:POST": Proof("test_device_results_census_D02.py",
        "test_label_result_retry_returns_the_stored_receipt",
        "test_label_result_changed_outcome_under_the_same_key_is_a_typed_conflict", ("device-label-command-result",)),
    "apps.devices.views_printer_protocol.DevicePrinterResultView:POST": Proof("test_device_results_census_D02.py",
        "test_printer_result_retry_is_a_no_op_on_the_claimed_report",
        "test_printer_result_changed_report_under_the_same_key_is_a_typed_conflict", ("device-printer-job-result",)),
    "apps.devices.views_integrations.DeviceIntegrationJobReportView:POST": Proof("test_device_results_census_D02.py",
        "test_agent_report_retry_returns_the_same_job_and_audits_once",
        "test_agent_report_changed_run_under_the_same_identity_is_a_typed_conflict", ("device-integration-job-report",),
        "CENSUS-D02-11"),
    "apps.devices.views_adapter_media.AdapterConfigAckView:POST": Proof("test_adapter_acks_census_D02.py",
        "test_config_ack_retry_returns_the_stored_acknowledgement",
        "test_config_ack_changed_intent_conflicts_without_writing", ("device-adapter-config-ack",)),
    "apps.devices.views_adapter_more.AdapterJobAckView:POST": Proof("test_adapter_acks_census_D02.py",
        "test_job_ack_retry_is_a_no_op_on_the_bound_run",
        "test_job_ack_changed_external_run_is_a_typed_conflict", ("device-adapter-job-ack",)),
    "apps.devices.views_adapter_more.AdapterJobReportView:POST": Proof("test_adapter_acks_census_D02.py",
        "test_job_report_retry_is_a_no_op_on_the_claimed_report",
        "test_job_report_changed_report_under_the_same_key_is_a_typed_conflict", ("device-adapter-job-report",)),
    "apps.devices.views_adapter_media.AdapterOfflineDecisionsView:POST": Proof("test_adapter_acks_census_D02.py",
        "test_offline_decision_retry_returns_duplicate_with_one_access_log_row",
        "test_offline_decision_changed_under_the_same_key_is_a_typed_conflict", ("device-adapter-offline-decisions",),
        "CENSUS-D02-10"),
    "apps.devices.views_adapter.AdapterStatusView:POST": Proof("test_adapter_state_census_D02.py",
        "test_status_retry_is_stale_and_stores_nothing_but_the_heartbeat",
        "test_status_changed_state_at_the_same_observation_is_stale_without_writing", ("device-adapter-status",)),
    "apps.devices.views_adapter_media.AdapterArtifactCompleteView:POST": Proof("test_adapter_state_census_D02.py",
        "test_artifact_completion_retry_answers_ready_without_promoting_or_charging_again", "",
        ("device-adapter-artifact-complete",)),
    # Round 7: provider redelivery keyed by the authenticated provider event identity.
    "apps.integrations.views_bounce.ProviderBounceWebhookView:POST": Proof("test_provider_webhooks_census_D02.py",
        "test_native_email_provider_redelivery_records_one_receipt_and_one_suppression", "", ("email-provider-webhook",)),
    "apps.integrations.notification_wa_meta_views.MetaWebhookView:POST": Proof("test_provider_webhooks_census_D02.py",
        "test_whatsapp_meta_stop_redelivery_keeps_one_ingress_receipt", "", ("whatsapp-meta-webhook",)),
    "apps.integrations.notification_wa_twilio_views.TwilioWhatsAppWebhookView:POST": Proof("test_provider_webhooks_census_D02.py",
        "test_whatsapp_twilio_redelivery_keeps_one_ingress_receipt", "", ("whatsapp-twilio-inbound", "whatsapp-twilio-status")),
    "apps.managed_hosting.views_space.StripeHostingCallbackView:POST": Proof("test_provider_webhooks_census_D02.py",
        "test_managed_hosting_stripe_redelivery_settles_the_invoice_once", "", ("managed-hosting-stripe-webhook",)),
    "apps.managed_hosting.views_space.RazorpayHostingCallbackView:POST": Proof("test_provider_webhooks_census_D02.py",
        "test_managed_hosting_razorpay_redelivery_settles_the_invoice_once", "", ("managed-hosting-razorpay-webhook",)),
    "apps.payments_rail.views_connect.StripeConnectWebhookView:POST": Proof("test_provider_webhooks_census_D02.py",
        "test_stripe_connect_deauthorization_redelivery_applies_once", "", ("stripe-connect-webhook",)),
    "apps.admin_api.views_machine_service_actions.MachineServiceCancelView:POST": Proof("test_service_cancel_census_D02.py",
        "test_staff_cancel_retry_answers_the_cancelled_request_without_writing",
        "test_staff_cancel_with_another_reason_keeps_the_first_cancellation", ("admin-machine-service-request-cancel",)),
    "apps.hardware_requests.replay_views.KioskReplayPrepareView:POST": Proof("test_kiosk_replay_census_D02.py",
        "test_prepare_retry_returns_the_same_replay_without_writing",
        "test_prepare_changed_envelope_under_the_same_command_is_a_typed_conflict", ("kiosk-replay-prepare",)),
    "apps.hardware_requests.replay_views.KioskReplayExecuteView:POST": Proof("test_kiosk_replay_census_D02.py",
        "test_execute_retry_returns_the_stored_result_with_one_box_scan",
        "test_execute_changed_envelope_under_the_same_command_is_a_typed_conflict", ("kiosk-replay-execute",)),
    "apps.hardware_requests.replay_recovery_views.ReplayRecoveryResolveView:POST": Proof("test_replay_resolve_census_D02.py",
        "test_resolve_retry_returns_the_recorded_review_without_writing",
        "test_resolve_with_a_different_resolution_is_a_typed_conflict", ("admin-kiosk-replay-resolve",)),
    "apps.hardware_requests.contextual_equipment_views.ContextualSelfView:POST": Proof("test_contextual_census_D02.py",
        "test_contextual_retry_replays_the_first_request",
        "test_contextual_changed_intent_under_the_same_key_is_a_typed_conflict", ("contextual-request-self",)),
    "apps.hardware_requests.contextual_equipment_views.ContextualStaffView:POST": Proof("test_contextual_census_D02.py",
        "test_contextual_retry_replays_the_first_request",
        "test_contextual_changed_intent_under_the_same_key_is_a_typed_conflict", ("contextual-request-staff",)),
    "apps.events.views_checkin_offline.EventOfflineSyncView:POST": Proof("test_checkin_sync_census_D02.py",
        "test_offline_sync_retry_is_a_duplicate_operation_with_one_check_in",
        "test_offline_sync_changed_item_under_a_used_operation_is_a_typed_conflict",
        ("admin-event-check-in-offline-sync",)),
    "apps.events.views_checkin_lists.CheckInListScanView:POST": Proof("test_checkin_list_scan_census_D02.py",
        "test_list_scan_retry_answers_the_stored_collection_without_writing",
        "test_list_scan_changed_intent_is_a_typed_conflict_without_writing",
        ("events-programme-admin-checkin-list-scan", "<unnamed>"), "CENSUS-D02-14"),
    "apps.makerspaces.views_guest_passes.SponsoredGuestsView:POST": Proof("test_sponsored_guest_census_D02.py",
        "test_sponsored_guest_retry_keeps_one_pass_and_the_generic_answer",
        "test_sponsored_guest_key_cannot_bring_another_guest", ("member-sponsored-guests",)),
    "apps.events.views_staff_tools.EventRegistrationAnswersView:PATCH": Proof("test_registration_answers_census_D02.py",
        "test_answer_edit_retry_and_changed_edit_under_one_operation_id",
        "test_answer_edit_retry_and_changed_edit_under_one_operation_id", ("admin-event-registration-answers",),
        "CENSUS-D02-12"),
    "apps.events.views_equipment_window.EventEquipmentPlanView:POST": Proof("test_equipment_plan_census_D02.py",
        "test_equipment_plan_retry_replays_each_participant_request",
        "test_equipment_plan_changed_under_the_same_key_refuses_each_row", ("event-equipment-plan",)),
    "apps.events.views_admin_registrations.EventRegistrationListView:POST": Proof("test_staff_registration_census_D02.py",
        "test_staff_registration_retry_and_other_member_under_one_operation_id",
        "test_staff_registration_retry_and_other_member_under_one_operation_id", ("admin-event-registration-list",),
        "CENSUS-D02-13"),
    "apps.events.certificates.library_views.LibraryCopyView:POST": Proof("test_library_copy_census_D02.py",
        "test_library_copy_replays_the_revision_and_refuses_another_valid_revision",
        "test_library_copy_replays_the_revision_and_refuses_another_valid_revision",
        ("events-programme-tenant-admin-copy-to-event",)),
    "apps.events.views_booking_decision.EventBookingDecisionView:POST": Proof("test_booking_decision_census_D02.py",
        "test_booking_decision_replays_and_conflicts_on_another_real_booking",
        "test_booking_decision_replays_and_conflicts_on_another_real_booking", ("admin-event-booking-link",)),
    "apps.inventory.views_consumables.ConsumableUseView:POST": Proof("test_consumable_use_census_D02.py",
        "test_linked_consumable_replay_keeps_one_adjustment_and_changed_quantity_conflicts",
        "test_linked_consumable_replay_keeps_one_adjustment_and_changed_quantity_conflicts", ("admin-consumable-use",)),
    "apps.events.views_certificate_templates.EventCertificateArtworkFinalizeView:POST": Proof("test_artwork_finalize_census_D02.py",
        "test_artwork_finalization_retries_return_the_same_resource_without_more_storage_or_rows", "",
        ("admin-event-certificate-artwork-finalize",)),
    "apps.events.submissions.views_fees.EntryFeeView:POST": Proof("test_entry_fee_census_D02.py",
        "test_entry_fee_retry_preserves_the_first_debt_and_its_frozen_price", "",
        ("events-programme-member-teams-entry-fee",)),
    "apps.events.hackathons.views_decisions.DecisionPreviewView:POST": Proof("test_previews_census_D02.py",
        "test_preview_identical_retry_has_the_exact_answer_and_no_additional_effect",
        "test_preview_changed_intent_under_the_same_key_is_an_exact_conflict",
        ("events-programme-admin-application-decisions-preview",), "CENSUS-D02-15"),
    "apps.events.mentoring.views_operations.AssignmentPreviewView:POST": Proof("test_previews_census_D02.py",
        "test_preview_identical_retry_has_the_exact_answer_and_no_additional_effect",
        "test_preview_changed_intent_under_the_same_key_is_an_exact_conflict",
        ("events-programme-admin-mentor-assignments-preview", "<unnamed>"), "CENSUS-D02-15"),
    "apps.events.judging.views_results.ResultsPreview:POST": Proof("test_previews_census_D02.py",
        "test_preview_identical_retry_has_the_exact_answer_and_no_additional_effect",
        "test_preview_changed_intent_under_the_same_key_is_an_exact_conflict",
        ("events-programme-admin-results-preview",), "CENSUS-D02-15"),
    "apps.maintenance.repairs.views_loan_handoff.LoanRepairsView:POST": Proof("test_loan_repairs_census_D02.py",
        "test_loan_repair_identical_retry_returns_the_first_issue_without_more_effects",
        "test_loan_repair_changed_note_under_the_same_line_is_a_typed_conflict", ("admin-loan-repairs",), "CENSUS-D02-16"),
    "apps.events.judging.views_prize.PrizeClaimReveal:POST": Proof("test_prize_reveal_census_D02.py",
        "test_prize_reveal_retry_preserves_the_answer_with_one_exact_disclosure_audit",
        "test_prize_reveal_changed_reason_under_the_same_key_is_a_typed_conflict",
        ("events-programme-admin-prize-claim-reveal",), "CENSUS-D02-17"),
    "apps.payments.event_payouts.views_finance.RevealPayeeView:POST": Proof("test_payout_reveal_census_D02.py",
        "test_payee_reveal_retry_preserves_the_answer_with_one_exact_disclosure_audit",
        "test_payee_reveal_changed_reason_under_the_same_key_is_a_typed_conflict",
        ("finance-event-payee-reveal",), "CENSUS-D02-21 fixed in FIX-887"),
    "apps.payments.event_payouts.views_member.MemberPayeeRevealView:POST": Proof("test_payout_reveal_census_D02.py",
        "test_payee_reveal_retry_preserves_the_answer_with_one_exact_disclosure_audit",
        "test_payee_reveal_changed_reason_under_the_same_key_is_a_typed_conflict",
        ("member-event-payee-reveal",), "CENSUS-D02-21 fixed in FIX-887"),
    "apps.events.views_public.PublicEventRegistrationView:POST": Proof("test_registration_create_census_D02.py",
        "test_registration_create_identical_retry_preserves_the_first_response_and_effects",
        "test_registration_create_changed_answer_under_the_same_key_is_a_typed_conflict",
        ("public-event-register",), "CENSUS-D02-18"),
    "apps.events.views_member_events.MemberCollaborativeEventRegistrationView:POST": Proof("test_registration_create_census_D02.py",
        "test_registration_create_identical_retry_preserves_the_first_response_and_effects",
        "test_registration_create_changed_answer_under_the_same_key_is_a_typed_conflict",
        ("member-collaborative-event-register",), "CENSUS-D02-18"),
    "apps.events.views_station_badges.EventStationBadgeReceiptsView:POST": Proof("test_station_replay_census_D02.py",
        "test_station_identical_retry_has_one_print_and_only_its_documented_sync_summary",
        "test_station_changed_badge_intent_is_a_typed_conflict_without_more_effects", ("event-check-in-station-badge-receipts",)),
    "apps.events.views_checkin_station.EventStationSyncView:POST": Proof("test_station_replay_census_D02.py",
        "test_station_identical_retry_has_one_print_and_only_its_documented_sync_summary",
        "test_station_changed_checkin_subject_under_the_same_operation_is_a_typed_conflict",
        ("event-check-in-station-sync",)),
    "apps.admin_api.views_machine_consumables.MachineConsumptionLogView:POST": Proof("test_once_commands_census_D02.py",
        "test_machine_use_replays_once_and_refuses_another_quantity",
        "test_machine_use_replays_once_and_refuses_another_quantity", ("admin-machine-consumption-log",)),
    "apps.admin_api.views_machine_service_printer.MachineServicePrinterPoolAdjustmentView:POST": Proof("test_once_commands_census_D02.py",
        "test_pool_correction_replays_once_and_refuses_another_delta",
        "test_pool_correction_replays_once_and_refuses_another_delta", ("admin-machine-service-printer-pool-adjustments",)),
    "apps.payments.donations.views_staff.DonationListView:POST": Proof("test_once_commands_census_D02.py",
        "test_desk_gift_replays_once_and_refuses_another_donor",
        "test_desk_gift_replays_once_and_refuses_another_donor", ("admin-donations",)),
    "apps.payments.views_collection_sheet.CashHandoverView:POST": Proof("test_once_commands_census_D02.py",
        "test_cash_handover_replays_once_and_refuses_another_amount",
        "test_cash_handover_replays_once_and_refuses_another_amount", ("billing-cash-handover",)),
    "apps.payments.views_ledger.LedgerEntryListView:POST": Proof("test_once_commands_census_D02.py",
        "test_ledger_entry_replays_once_and_refuses_another_amount",
        "test_ledger_entry_replays_once_and_refuses_another_amount", ("finance-entries",)),
    "apps.shop.views_staff_pos.ShopPosSaleView:POST": Proof("test_once_commands_census_D02.py",
        "test_counter_sale_replays_once_and_refuses_another_reference",
        "test_counter_sale_replays_once_and_refuses_another_reference", ("admin-shop-pos-sale",)),
    "apps.admin_api.views_machine_service_actions.MachineServiceCloseFailedView:POST": Proof(
        "test_once_floor_census_D02.py", "test_closing_a_failed_job_again_writes_nothing",
        "", ("admin-machine-service-request-close-failed",)),
    "apps.admin_api.views_machine_service_printer.MachineServiceTypedManualUsageView:POST": Proof(
        "test_once_floor_census_D02.py", "test_typed_usage_replays_one_entry_and_refuses_other_minutes",
        "test_typed_usage_replays_one_entry_and_refuses_other_minutes", ("admin-machine-service-printer-typed-manual-usage",)),
    "apps.hardware_requests.handover_views.ReturnRequestView:POST": Proof(
        "test_once_floor_census_D02.py", "test_return_replays_once_on_both_routes_and_refuses_another_count",
        "test_return_replays_once_on_both_routes_and_refuses_another_count", ("guest-admin-request-return", "request-return")),
    "apps.hardware_requests.kiosk_views.KioskOnlineCommandView:POST": Proof(
        "test_once_floor_census_D02.py", "test_kiosk_return_replays_once_and_refuses_another_count",
        "test_kiosk_return_replays_once_and_refuses_another_count", ("kiosk-station-command-online",)),
    "apps.maintenance.repairs.views_maintenance.MachineScheduleRunView:POST": Proof(
        "test_once_floor_census_D02.py", "test_machine_run_replays_one_log_and_refuses_another_summary",
        "test_machine_run_replays_one_log_and_refuses_another_summary", ("admin-machine-maintenance-run",)),
    "apps.maintenance.repairs.views_maintenance.SubjectScheduleRunView:POST": Proof(
        "test_once_floor_census_D02.py", "test_room_run_replays_one_log_and_refuses_another_summary",
        "test_room_run_replays_one_log_and_refuses_another_summary", ("admin-subject-maintenance-run",)),
    "apps.maintenance.views_logs.MaintenanceLogListCreateView:POST": Proof(
        "test_once_floor_census_D02.py", "test_maintenance_log_replays_one_row_and_refuses_another_summary",
        "test_maintenance_log_replays_one_row_and_refuses_another_summary", ("admin-maintenance-log-list-create",)),
    "apps.events.views_ticketing_claims.TicketTransferOfferView:POST": Proof(
        "test_once_gifts_census_D02.py", "test_ticket_offer_replays_one_transfer_and_refuses_another_address",
        "test_ticket_offer_replays_one_transfer_and_refuses_another_address", ("member-ticket-transfer",)),
    "apps.payments.donations.views_public.DonationCreateView:POST": Proof(
        "test_once_gifts_census_D02.py", "test_public_gift_replays_one_donation_and_refuses_another_amount",
        "test_public_gift_replays_one_donation_and_refuses_another_amount", ("public-donations",)),
    "apps.payments.donations.views_sponsors.ChargeListView:POST": Proof(
        "test_once_gifts_census_D02.py", "test_sponsor_charge_replays_one_debt_and_refuses_another_amount",
        "test_sponsor_charge_replays_one_debt_and_refuses_another_amount", ("admin-sponsor-charges",)),
    "apps.events.programme.broadcast_views.BroadcastDetailView:PATCH": Proof(
        "test_once_programme_census_D02.py", "test_draft_save_replays_one_version_and_refuses_another_subject",
        "test_draft_save_replays_one_version_and_refuses_another_subject", ("events-programme-admin-broadcasts-detail",)),
    "apps.events.programme.broadcast_views.BroadcastPreviewView:POST": Proof(
        "test_once_programme_census_D02.py", "test_preview_replays_one_snapshot_and_refuses_another_version",
        "test_preview_replays_one_snapshot_and_refuses_another_version", ("events-programme-admin-broadcasts-preview",)),
    "apps.events.programme.broadcast_views.BroadcastScheduleView:POST": Proof(
        "test_once_programme_census_D02.py", "test_schedule_replays_one_booking_and_refuses_another_time",
        "test_schedule_replays_one_booking_and_refuses_another_time", ("events-programme-admin-broadcasts-schedule",)),
    "apps.events.programme.broadcast_views.BroadcastTestView:POST": Proof(
        "test_once_programme_census_D02.py", "test_self_test_replays_one_mail_and_refuses_another_preview",
        "test_self_test_replays_one_mail_and_refuses_another_preview", ("events-programme-admin-broadcasts-test",)),
    "apps.events.programme.broadcast_views_extra.BroadcastSendView:POST": Proof(
        "test_once_programme_census_D02.py", "test_send_replays_one_dispatch_and_refuses_another_count",
        "test_send_replays_one_dispatch_and_refuses_another_count", ("events-programme-admin-broadcasts-send",)),
    "apps.events.programme.views.EventFormView:PUT": Proof(
        "test_once_programme_census_D02.py", "test_form_save_replays_one_revision_and_refuses_another_schema",
        "test_form_save_replays_one_revision_and_refuses_another_schema", ("events-programme-admin-form-detail",)),
    "apps.events.programme.views.PublishingView:PATCH": Proof(
        "test_once_programme_census_D02.py", "test_publishing_replays_one_change_and_refuses_another_listing",
        "test_publishing_replays_one_change_and_refuses_another_listing", ("events-programme-admin-programme-publishing",)),
    "apps.events.views_broadcasts.EventBroadcastActionView:POST": Proof(
        "test_once_programme_census_D02.py", "test_legacy_queue_and_cancel_take_effect_once",
        "", ("admin-event-broadcast-cancel", "admin-event-broadcast-queue")),
    "apps.events.views_broadcasts.EventBroadcastListView:POST": Proof(
        "test_once_programme_census_D02.py", "test_composer_create_replays_one_draft_and_refuses_another_subject",
        "test_composer_create_replays_one_draft_and_refuses_another_subject", ("admin-event-broadcasts",)),
    "apps.events.views_registration_own_answers.MemberEventRegistrationAnswersView:PATCH": Proof(
        "test_once_programme_census_D02.py", "test_own_answers_sent_twice_stay_the_same_and_send_nothing",
        "", ("member-event-registration-answers",)),
}

# Whole-operation exclusions: exact keys only, never app/prefix wildcards.
EXEMPTIONS = {
    "apps.devices.views_adapter_push.AdapterWebhookView:PUT": "Configures an outbound adapter push URL; it is not inbound event handling and accepts no operation key.",
    "apps.devices.views_adapter_push.AdapterWebhookView:DELETE": "Disables outbound adapter push configuration; it is not an inbound webhook handler.",
    "apps.devices.views_adapter_push.AdapterWebhookRotateView:POST": "Rotates the outbound adapter push secret; it is not an inbound webhook handler.",
    "apps.devices.views_adapter_admin.AdapterBindingCreateView:POST": "Binding capability choices reference event descriptions; binding creation itself advertises no keyed replay contract.",
    "apps.devices.views_adapter_admin.AdapterBindingCommandView:POST": "Command capability choices reference event descriptions; enqueue itself advertises no keyed replay contract.",
}

# Aspect exclusions retain the operation's replay obligation.
ASPECT_EXEMPTIONS = {
    "apps.admin_api.views_machine_service_actions.MachineServiceCloseFailedView:POST#changed_body": "Bodyless state command: the URL-selected failed job is the whole identity and a closed job writes nothing; there is no body or key to change (595.1).",
    "apps.events.views_broadcasts.EventBroadcastActionView:POST#changed_body": "Legacy queue and cancel take an empty body and are decided by the campaign's state; version 2 cancel replays through the programme command receipt (595.1).",
    "apps.events.views_registration_own_answers.MemberEventRegistrationAnswersView:PATCH#changed_body": "No operation key: another body is another edit of the caller's own answers; nothing is booked, sent or charged.",
    "apps.events.views_certificate_templates.EventCertificateArtworkFinalizeView:POST#changed_body": "Empty StrictSerializer: the URL-selected artwork is the complete natural identity; there is no mutable input (595.1).",
    "apps.events.submissions.views_fees.EntryFeeView:POST#changed_body": "request=None: the leader's URL-selected project is the complete fee identity; there is no body, amount or operation key (595.1).",
    "apps.events.views_short_links_admin.EventShortLinkView:POST#changed_body": "Bodyless natural-key create-or-get accepts neither an operation key nor a mutable body.",
    "apps.payments.views.StripeWebhookView:POST#changed_body": "Provider redelivery is keyed by the authenticated event ID; client-command body conflicts are not this webhook's contract.",
    "apps.payments.views.RazorpayWebhookView:POST#changed_body": "Provider redelivery is keyed by the authenticated event ID; client-command body conflicts are not this webhook's contract.",
    "apps.integrations.views_bounce.BounceWebhookView:POST#changed_body": "Provider event redelivery is the required dimension here, rather than client-command conflict handling.",
    "apps.integrations.views.TelegramWebhookView:POST#changed_body": "Provider updates are authenticated facts, not client commands; callbacks must remain inert.",
    "apps.integrations.views_messaging_webhooks.TwilioMessagingWebhookView:POST#changed_body": "Provider status/inbound redelivery is tested; status evolution under one MessageSid is a separate provider fact.",
    "apps.integrations.views_messaging_webhooks.MetaMessagingWebhookView:POST#changed_body": "Provider status evolution under one message ID is valid; only identical event redelivery is a no-op.",
    "apps.integrations.views_bounce.ProviderBounceWebhookView:POST#changed_body": "Provider redelivery is keyed by the authenticated provider event identity; client-command body conflicts are not this webhook's contract.",
    "apps.integrations.notification_wa_meta_views.MetaWebhookView:POST#changed_body": "Provider redelivery is keyed by the authenticated provider event identity; client-command body conflicts are not this webhook's contract.",
    "apps.integrations.notification_wa_twilio_views.TwilioWhatsAppWebhookView:POST#changed_body": "Provider redelivery is keyed by the authenticated provider event identity; client-command body conflicts are not this webhook's contract.",
    "apps.managed_hosting.views_space.StripeHostingCallbackView:POST#changed_body": "Provider redelivery is keyed by the authenticated provider event identity; client-command body conflicts are not this webhook's contract.",
    "apps.managed_hosting.views_space.RazorpayHostingCallbackView:POST#changed_body": "Provider redelivery is keyed by the authenticated provider event identity; client-command body conflicts are not this webhook's contract.",
    "apps.payments_rail.views_connect.StripeConnectWebhookView:POST#changed_body": "Provider redelivery is keyed by the authenticated provider event identity; client-command body conflicts are not this webhook's contract.",
    "apps.devices.views_adapter_media.AdapterArtifactCompleteView:POST#changed_body": "Bodyless completion of an artifact declared earlier; the artifact id in the path is the whole identity, so no changed body exists.",
}


def declared_cases():
    """Read only our literal CASES metadata; never import test modules to discover tests."""
    found = {}
    for path in sorted(HERE.glob("test_*_census_D02.py")):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "CASES" for t in node.targets):
                for key in ast.literal_eval(node.value):
                    if key in found:
                        raise AssertionError("Duplicate D02 case: " + key)
                    found[key] = path.name
    return found


def assertion_lines(proof, kind):
    name = getattr(proof, kind)
    tree = ast.parse((HERE / proof.file).read_text(encoding="utf-8-sig"))
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name]
    assert len(functions) == 1, (proof.file, kind, name)
    return [node.lineno for node in ast.walk(functions[0]) if isinstance(node, ast.Assert)]
