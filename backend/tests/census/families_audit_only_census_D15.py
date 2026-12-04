"""AUDIT-ONLY module-rule families (class ``audit_only_module``): the transition is audited, nobody is told.

Decision 605 lists the transitions that notify (security/authority, hosting invoices, accountability, gallery,
quota/failure alerts); every other state change below is one of these module rules (PROPOSED DECISION 620, recorded in
NOTIF-FIX5.md). A rule is (id, regex over ``path::qualname``, reason, module-rule id).
"""
from tests.census.families_module_rules_census_D15 import M1, M2, M3, M4, M5, M6, rule  # noqa: F401


RULES = (
    rule("acct-admin-config", r"^apps/accounts/(admin_account_forms|admin_ip_access|ip_rule_edits|views_platform_ip_access)\.py", M1),
    rule("acct-self-service", r"^apps/accounts/(views_self_service|passkeys/services)\.py::(AccountProfileView|AccountSessionDetailView|rename)", M2),
    rule("acct-invitation-revoke", r"^apps/accounts/(services_staff_invitations|services_password_reset)\.py", M5),
    rule("admin-api-jobs-reads", r"^apps/admin_api/(views_platform_cross_space|views_platform_defaults)\.py", M3),
    rule("admin-api-intake", r"^apps/admin_api/(api_key_request_views|views_subdomain_requests|views_bulk_sheet|bulk_import_members_units)\.py", M5),
    rule("admin-api-config", r"^apps/admin_api/", M1),
    rule("apiclients-self", r"^apps/apiclients/(views_oauth|views_tokens)\.py", M2),
    rule("apiclients-config", r"^apps/apiclients/", M1),
    rule("bookings-read", r"^apps/bookings/views_integration\.py", M3),
    rule("bookings-ledger", r"^apps/bookings/(organization_hours_admin|organization_hours)\.py", M6),
    rule("bookings-config", r"^apps/bookings/(services_broadcasts|services_gallery|services_passes|services_rules|services_website|views_feed)\.py", M1),
    rule("boxes-evidence", r"^apps/boxes/", M4),
    rule("event-reimbursements-ledger", r"^apps/event_reimbursements/(budget_service|claim_workflow)\.py", M6),
    rule("id-programmes-config", r"^apps/id_programmes/", M1),
    rule("inventory-config", r"^apps/inventory/(admin|admin_image_uploads|equipment_kit_services|equipment_plan_service)\.py", M1),
    rule("inventory-self", r"^apps/inventory/notify_me\.py", M2),
    rule("inventory-stock", r"^apps/inventory/(availability_stock|tracking_conversion)\.py", M6),
    rule("hardware-waitlist-claim", r"^apps/hardware_requests/waitlist\.py::bind_claim", M5),
    rule("hosting-cancel", r"^apps/hosting_requests/workflow\.py::cancel_invitation", M5),
    rule("machines-ledger", r"^apps/machines/(sessions_service|supervised|downtime)\.py", M6),
    rule("machines-config", r"^apps/machines/(consumable_profile_services|induction|policy_settings|template_apply|type_documents|type_setup|views_consumable_profiles|views_intake|views_materials)\.py", M1),
    rule("machines-storage", r"^apps/machines/(job_files|service_storage|service_storage_attach|public_printer_service)\.py", M4),
    rule("maintenance-self", r"^apps/maintenance/calendar_feed\.py", M2),
    rule("maintenance-records", r"^apps/maintenance/(incidents/services|repairs/maintenance_subjects|repairs/optin|repairs/services_contacts|repairs/services_issues|services_documents|work_orders)", M5),
    rule("managed-hosting-payment-mismatch", r"^apps/managed_hosting/(online\.py::_flag_mismatch|online_unapplied\.py::flag_unapplied)$", M6),
    rule("managed-hosting-config", r"^apps/managed_hosting/", M1),
    rule("operations-reads", r"^apps/operations/(report_download|reports|views_platform_overview)\.py", M3),
    rule("operations-ledger", r"^apps/operations/(services_qr_assets|services_stocktake_workflow|views_containers|views_qr_batches|admin_qr_batches)\.py", M6),
    rule("operations-config", r"^apps/operations/(views_legal|views_report_schedules|views_report_views|views_saved_views|views_stocktake_discipline|views_problem_reports)\.py", M1),
    rule("organizations-self", r"^apps/organizations/(services_profiles|services_invitations|services_owner|services_console|admin_organizations|admin_memberships)\.py", M5),
    rule("payments-reads", r"^apps/payments/(donations/views_staff_area|event_payouts/downloads|event_payouts/exports)\.py", M3),
    rule("payments-evidence", r"^apps/payments/event_payouts/(attachment_|cleanup|payee_workflow|portable|purge|annual_review)", M4),
    rule("payments-ledger", r"^apps/payments/(cash_handover|donations/pledges|ledger_api|pay_links|services_refund_cases|services_checkout_audit|services_mobile|services_mobile_razorpay|connect|pricing/waivers|event_payouts/policy_workflow)", M6),
    rule("payments-config", r"^apps/payments/(admin|donations/sponsors|donations/views_sponsor_logo|donations/views_sponsors|donations/views_staff|pricing/discount_services|views_billing|views_event_money|views_finance|views_refund_policies|views_tax|providers/razorpay)", M1),
    rule("payments-rail-config", r"^apps/payments_rail/", M5),
    rule("procurement-records", r"^apps/procurement/(services_vendors|views_items|views_receipts)\.py", M1),
    rule("shop-config", r"^apps/shop/(event_offers|services_catalogue|views_staff_images)\.py", M1),
    rule("shop-ledger", r"^apps/shop/services_cash\.py", M6),
    rule("shop-checkout-restart", r"^apps/shop/checkout_restart\.py", M2),
    rule("space-controls-announce", r"^apps/space_controls/(announcements|superadmin_bypass)\.py", M1),
    rule("space-controls-schedule", r"^apps/space_controls/services_schedule\.py::(schedule|cancel)", M5),
    rule("warranty-records", r"^apps/warranty/", M1),
    rule("makerspaces-self-service", r"^apps/makerspaces/(account_profile|account_profile_children_views|member_card_views|member_card_storage|membership_consent|membership_invite_links|profile_images|profile_project_import|profile_settings|public_profile_handles|membership_summary|minors|waiver_services|volunteer_hours|volunteer_credit)", M2),
    rule("makerspaces-evidence", r"^apps/makerspaces/(member_card_services|guest_pass_lifecycle|public_page_services|resource_grants_services|domain_audit|storage_reservation_cleanup|public_page_asset_cleanup|migration_support/)", M4),
    rule("makerspaces-intake", r"^apps/makerspaces/(archive_requests|invitation_request_services|membership_erasure|membership_verification|membership_records|membership_renewal_desk|membership_titles|member_register_bulk|kiosk_station_services|station_operator_leases|lifecycle_archive|import_lifecycle|admin_capabilities|admin_images|views_admission)", M5),
    rule("makerspaces-config", r"^apps/makerspaces/", M1),
)

from tests.census.families_events_audit_census_D15 import AUDIT_ONLY as _EVENTS  # noqa: E402  (decision 626)

RULES = RULES + _EVENTS

from tests.census.families_audit_only_join_census_D15 import RULES as _JOIN  # noqa: E402  (INTEGRATE-2)

RULES = _JOIN + RULES
