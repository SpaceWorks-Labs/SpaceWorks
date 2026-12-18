"""R3 reviewed callback/verb contracts (decision 619), each read from the handler's explicit authority call.

Review rule used for every row below, independent of HTTP and of the profiler log:
* "all": the handler (or its permission class/helper) REQUIRES the action (require_action,
  rbac.can, a Can*/HasMakerspaceAction permission, an action_space/finance_space guard).
* "filter": the only authority is an action-scoped lookup (rbac.scope_by_action,
  makerspaces_for_action). Without a separate base gate, a role lacking the action is refused
  (verdict() rule); it is never credited with an empty-page expectation (593(2)).
Only verbs whose handler was read are listed; unlisted verbs of the same class stay named gaps.
Class names are unique repo-wide. ROW expectations come from fixed_roles STORED|IMPLIED_FOR via
verdict(), never from a response. A row the handler does not honour fails verify_policy loudly.
"""

# 1290 sweep: finance or event-review admission, with a separate finance-only gate; backend/apps/event_reimbursements/http.py:59-76
_SCREENING = (("any_except", ("manage_events", "view_finance")),)
_PROGRAMME_FINANCE = (("all", ("view_finance",)), ("refusal_code", ("finance_required", "when:manage_events")))

ROWS = (
    ("apps.warranty.views", "AssetWarrantyView", "GET PUT", (("all", ("edit_inventory",)),)),
    ("apps.inventory.views_consumable_sources", "ConsumableSourceListView", "GET", (("all", ("edit_inventory",)),)),
    ("apps.inventory.views_consumables", "ConsumableUseView", "POST", (("all", ("edit_inventory",)),)),
    ("apps.admin_api.views_inventory_export", "InventoryExportView", "GET", (("all", ("edit_inventory",)),)),
    ("apps.admin_api.views_machine_publicity", "MachinePublicityView", "GET PATCH", (("all", ("manage_machines",)),)),
    ("apps.admin_api.views_archive_requests", "MakerspaceArchiveRequestWithdrawView", "POST", (("all", ("manage_makerspace",)),)),
    ("apps.admin_api.views_archive_requests", "MakerspaceArchiveRequestListCreateView", "GET POST", (("all", ("manage_makerspace",)),)),
    ("apps.backup.views_backup_status", "MakerspaceBackupStatusView", "GET", (("all", ("manage_makerspace",)),)),
    ("apps.admin_api.views_space_email_test", "MakerspaceEmailTestView", "POST", (("all", ("manage_makerspace",)),)),
    ("apps.machines.service_reports_views", "MakerspaceMachineServiceReportView", "GET", (("all", ("manage_machines",)),)),
    ("apps.operations.views_legal", "SpaceLegalPageView", "GET PUT", (("all", ("manage_makerspace",)),)),
    ("apps.tenant_migration.views_selfhost_move", "SelfHostMoveRequestView", "GET POST", (("all", ("manage_makerspace",)),)),
    ("apps.admin_api.views_platform_monitoring", "MakerspaceUsageView", "GET", (("all", ("manage_makerspace",)),)),
    ("apps.warranty.views_report", "MakerspaceWarrantyReportView", "GET", (("any", ("edit_inventory", "manage_machines")),)),
    ("apps.admin_api.views_integration_health", "IntegrationHealthView", "GET", (("all", ("manage_makerspace",)),)),
    ("apps.admin_api.views_domain_verification", "MakerspaceVerifyDomainView", "POST", (("all", ("manage_makerspace",)),)),
    ("apps.integrations.views", "TelegramTestAlertView", "POST", (("all", ("manage_makerspace",)),)),
    ("apps.operations.views_ledger", "LedgerExportView", "GET", (("all", ("view_inventory",)),)),
    ("apps.operations.views_ledger", "LedgerView", "GET", (("all", ("view_inventory",)),)),
    ("apps.operations.views_problem_reports", "ProblemReportListView", "GET", (("all", ("edit_inventory",)),)),
    ("apps.operations.views_problem_reports", "ProblemReportResolveView", "POST", (("all", ("edit_inventory",)),)),
    ("apps.operations.views_problem_reports", "ProblemReportTriageView", "POST", (("all", ("edit_inventory",)),)),
    ("apps.operations.views_qr_batches", "QrPrintBatchListCreateView", "GET POST", (("all", ("manage_qr",)),)),
    ("apps.hardware_requests.direct_loan_views", "DirectLoanListCreateView", "GET POST", (("all", ("issue_direct_loan",)),)),
    ("apps.hardware_requests.direct_loan_views", "DirectLoanMemberListView", "GET", (("all", ("issue_direct_loan",)),)),
    ("apps.hardware_requests.direct_loan_views", "DirectLoanReturnView", "POST", (("all", ("return_request",)),)),
    ("apps.hardware_requests.review_views", "AcceptRequestView", "POST", (("all", ("accept_request",)),)),
    ("apps.hardware_requests.review_views", "RejectRequestView", "POST", (("filter", ("reject_request",)),)),
    ("apps.hardware_requests.queue_views", "PendingRequestsView", "GET", (("filter", ("accept_request",)),)),
    ("apps.hardware_requests.queue_views", "AcceptedRequestsView", "GET", (("all", ("issue_request",)),)),
    ("apps.hardware_requests.queue_views", "RequestHistoryView", "GET", (("all", ("issue_request",)),)),
    ("apps.hardware_requests.handover_views", "IssueRequestView", "POST", (("filter", ("issue_request",)),)),
    ("apps.hardware_requests.handover_views", "AssignBoxView", "POST", (("filter", ("assign_box",)),)),
    ("apps.hardware_requests.handover_views", "SetReturnDueView", "POST", (("filter", ("accept_request",)),)),
    ("apps.payments.views_collection_sheet", "CashHandoverView", "POST", (("all", ("record_payment",)),)),
    ("apps.payments.views_collection_sheet", "CollectionSheetView", "POST", (("all", ("record_payment",)),)),
    ("apps.payments.views_pay_links", "StaffPayLinkView", "POST", (("all", ("record_payment",)),)),
    ("apps.payments.views_flags", "CaptureFlagListView", "GET", (("all", ("view_finance",)),)),
    ("apps.payments.views_flags", "CaptureFlagResolveView", "POST", (("all", ("view_finance",)),)),
    ("apps.payments.views_flags", "DisputeListView", "GET", (("all", ("view_finance",)),)),
    ("apps.payments.views_flags", "DisputeDetailView", "GET", (("all", ("view_finance",)),)),
    ("apps.evidence.views", "EvidenceUploadUrlView", "POST", (("all", ("upload_evidence",)),)),
    ("apps.admin_api.views_email_logs", "EmailLogListView", "GET", (("filter", ("manage_makerspace",)),)),
    # 1290 sweep: an email log missing from the action-scoped lookup is concealed; backend/apps/admin_api/views_email_logs.py:93-116
    ("apps.admin_api.views_email_logs", "EmailLogRetryView", "POST", (
        ("filter", ("manage_makerspace",)), ("refusal_code", ("404:not_found",)))),
    ("apps.events.views_collaborators", "EventCollaborationInboxView", "GET", (("filter", ("manage_events",)),)),
    ("apps.events.views_series_collaboration", "EventSeriesCollaborationInboxView", "GET", (("filter", ("manage_events",)),)),
    ("apps.admin_api.views_payment_settings", "StripeConnectOnboardingView", "POST", (("filter", ("manage_makerspace",)),)),
    ("apps.admin_api.views_setup_state", "MakerspaceSetupStateView", "GET", (("filter", ("manage_makerspace",)),)),
    ("apps.makerspaces.closed_notice", "PublicClosedNoticeView", "GET PUT", (("filter", ("manage_makerspace",)),)),
    ("apps.admin_api.views_notification_rules", "NotificationRulesView", "GET PATCH", (("filter", ("manage_makerspace",)),)),
    ("apps.payments.views_event_money", "EventMoneySettingsView", "GET PATCH", (("filter", ("manage_makerspace",)),)),
    ("apps.machines.views_materials", "MaterialListView", "GET POST", (("filter", ("manage_makerspace",)),)),
    ("apps.admin_api.views_needs_fix", "NeedsFixShelfListView", "GET", (("filter", ("view_inventory",)),)),
    ("apps.operations.views_containers", "ContainerContentsView", "GET", (("filter", ("view_inventory",)),)),
    ("apps.operations.views_containers", "ContainerHistoryView", "GET", (("filter", ("view_inventory",)),)),
    ("apps.operations.views_containers", "ContainerMoveView", "POST", (("filter", ("manage_qr",)),)),
    ("apps.operations.views_qr_batches", "AssetGenerateView", "POST", (("filter", ("manage_qr",)),)),
    ("apps.operations.views_qr_batches", "AssetQrView", "POST", (("filter", ("manage_qr",)),)),
    ("apps.operations.views_qr_batches", "QrPrintBatchDetailView", "GET", (("filter", ("manage_qr",)),)),
    ("apps.operations.views_qr_batches", "QrPrintBatchDownloadView", "GET", (("filter", ("manage_qr",)),)),
    ("apps.operations.views_qr_batches", "QrPrintBatchItemView", "POST", (("filter", ("manage_qr",)),)),
    ("apps.operations.views_stocktake", "StocktakeDetailView", "GET", (("filter", ("view_inventory",)),)),
    ("apps.notifications.views_broadcasts", "BroadcastCreateView", "GET POST", (("filter", ("manage_members",)),)),
    ("apps.devices.views_labels", "LabelCommandListView", "GET", (("filter", ("manage_qr",)),)),
    ("apps.payments.views_offline", "StaffClaimListView", "GET", (("filter", ("record_payment",)),)),
    ("apps.payments.views_offline", "SettlementConfirmationListView", "GET", (("filter", ("record_payment",)),)),
    # 1290 sweep: distinguish the finance admission gate from the row filter; backend/apps/payments/event_payouts/views_finance.py:21-26 and authority.py:32-39
    ("apps.payments.event_payouts.views_finance", "FinancePayoutListView", "GET", (
        ("all", ("view_finance",)), ("filter", ("view_finance",)), ("refusal_code", ("finance_required",)))),
    ("apps.integrations.delivery_views", "DeliveryTestView", "POST", (("filter", ("manage_makerspace",)),)),
    ("apps.presence.views_staff_related", "PresenceRelatedView", "GET", (("filter", ("manage_members",)),)),
    ("apps.hardware_requests.loan_depth_views", "StaffRequestCancelView", "POST", (("filter", ("accept_request",)),)),
    ("apps.evidence.views", "EvidenceDetailView", "GET", (("filter", ("upload_evidence",)),)),
    ("apps.operations.views_transfers", "StockTransferDetailView", "GET", (("filter", ("view_inventory",)),)),
    ("apps.admin_api.views_member_memberships", "AdminMembershipRequestListView", "GET", (("filter", ("manage_members",)),)),
    # 1290 sweep: admit event reviewers to the screening queues; backend/apps/event_reimbursements/views_admin.py:39-65
    ("apps.event_reimbursements.views_admin", "ClaimListView", "GET", _SCREENING),
    ("apps.event_reimbursements.views_admin", "RequestListView", "GET", _SCREENING),
    # 1290 sweep: keep the finance success and type the screening-role refusal; backend/apps/event_reimbursements/views_admin.py:19-28
    ("apps.event_reimbursements.views_admin", "ProgrammeView", "GET POST PATCH", _PROGRAMME_FINANCE),  # 1290 sweep: PATCH uses the same typed finance-only gate; backend/apps/event_reimbursements/views_admin.py:27-31 and http.py:59-76
    # 1290 sweep: decision 1233 retains the typed finance refusal after screening admission; backend/apps/event_reimbursements/views_admin.py:91-147 and http.py:59-76
    ("apps.event_reimbursements.views_admin", "AttendanceAttestView", "POST", _PROGRAMME_FINANCE),
    ("apps.event_reimbursements.views_admin", "ClaimExtendView", "POST", _PROGRAMME_FINANCE),
    ("apps.event_reimbursements.views_admin", "CorrectDecisionView", "POST", _PROGRAMME_FINANCE),
    ("apps.event_reimbursements.views_admin", "CrewPoolView", "POST", _PROGRAMME_FINANCE),
    ("apps.event_reimbursements.views_admin", "DirectBookingView", "POST", _PROGRAMME_FINANCE),
    ("apps.event_reimbursements.views_admin", "DirectBookingCancelView", "POST", _PROGRAMME_FINANCE),
    ("apps.event_reimbursements.views_admin", "ReceiptOverrideView", "POST", _PROGRAMME_FINANCE),
    # 1290 sweep: decision 1233 admits event reviewers to file a claim without granting finance authority; backend/apps/event_reimbursements/views_admin.py:150-162 and staff_claims.py:37-45
    ("apps.event_reimbursements.views_admin", "StaffClaimView", "POST", _SCREENING),
    # 1290 sweep: the addressed draft claim is visible only to finance; backend/apps/event_reimbursements/views_admin.py:70-76
    ("apps.event_reimbursements.views_admin", "ClaimDetailView", "GET", (
        ("filter", ("view_finance",)), ("area_object", ("base:manage_events", "area:view_finance")))),
)

POLICY = {(module + "." + cls, method): clauses
          for module, cls, methods, clauses in ROWS for method in methods.split()}
assert len(POLICY) == sum(len(methods.split()) for _, _, methods, _ in ROWS), "Duplicate R3 policy key"
