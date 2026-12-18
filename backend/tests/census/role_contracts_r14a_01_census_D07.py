"""R14 lane A shard 01 (D07 area lane A): payments, shop, procurement, warranty (decision 1066).

Every row is read from the handler's real authority code and written to the decision-593 expectation (standing without the action
is exactly 403, a stranger is 404). Where the code answers 404 for local staff the row stays red and the product defect is
listed in `handover/reports/codex/D07-R14A.md` (never classified as more open than the code enforces).

`("any_except", (<actions>))` with no exclusion is the "holds ANY listed action" clause whose proof may be a recorded `can()` OR an
action-scope lookup (`scope_by_action`), which the plain `any` kind does not accept; the payment services decide through scopes.

Subjects the matrix builds (`adapters/d07_builders_r14a.py`), each from the production writer:
* ledger entry: a manual expense in the `inventory` domain (`finance_scope.DOMAIN_ACTIONS`: edit_inventory) -> view_finance
  (everything) or edit_inventory;
* pending membership charge (the census fixture row, subject `makerspace_membership` -> manage_makerspace, cash by record_payment);
* paid-offline loan-deposit charge (`reconciliation_authority.SUBJECT_ACTIONS`: issue_request; cash by record_payment or the subject
  owner through `CASH_RECORD_ACTIONS`);
* hardware To-Buy item (`procurement.access.can_manage_kind`: edit_inventory) and printing item (manage_printing);
* warranty on an inventory asset (`warranty.access.enforce`: edit_inventory).
"""
_P = "apps.payments."
_FIN_OR_INV = (("any_except", ("view_finance", "edit_inventory")),)  # a LIST/CREATE gate
_FIN_BASE = ("view_finance", "edit_inventory", "manage_machines", "manage_bookings", "manage_events", "manage_shop",
             "manage_donations")  # finance_scope.finance_view.any: the roles that have the ledger surface
_ENTRY = (("area_object", tuple("base:" + a for a in _FIN_BASE) + ("area:view_finance", "area:edit_inventory")),)  # finance_scope: view_finance sees every domain, edit_inventory `inventory`
_AREA_QUEUE = ("view_finance", "manage_machines", "manage_bookings", "manage_events", "manage_makerspace",
               "manage_members", "issue_request", "return_request", "manage_shop")  # area_queue.owned_subject_types
_MEMBERSHIP_OWNER = (("area_object", tuple("base:" + a for a in _AREA_QUEUE) + ("area:view_finance", "area:manage_makerspace")),)  # area_queue.in_queue for a membership charge
_CASH = (("any_except", ("record_payment", "issue_request")),)  # offline_refund_queryset / _require_record_authority, loan deposit
# 1290 sweep: any cash action opens the gate, only loan-deposit authority reaches this fixture; backend/apps/payments/views_refunds_offline.py:20-29,54-62,100-108 and reconciliation_authority.py:14-65
_LOAN_MONEY_OUT = (
    ("filter", ("record_payment",)),  # 1290 sweep: record the finance scope as well as the subject decision; backend/apps/payments/services_refunds_offline.py:23-26
    ("area_object", ("base:manage_machines", "base:manage_bookings", "base:manage_events", "base:manage_makerspace",
                     "base:manage_members", "base:return_request", "base:manage_donations", "base:manage_shop",
                     "area:record_payment", "area:issue_request")),
)
_REFUND_CASE = ("view_finance", "manage_machines", "manage_bookings", "manage_events", "manage_makerspace", "manage_members",
                "issue_request", "return_request", "manage_donations", "manage_shop")  # refund_case_access.may_read_queue
_CASE_BASE = tuple("base:" + a for a in _REFUND_CASE)
# The subject is a BOOKING charge (`SUBJECT_ACTIONS`: manage_bookings): finance reads it, the Booking Manager reads and decides it.
_CASE_READ = (("area_object", _CASE_BASE + ("area:view_finance", "area:manage_bookings")),)
_CASE_DECIDE = (("area_object", _CASE_BASE + ("area:manage_bookings",)),)
_PRICING_READ = ("manage_makerspace", "view_finance", "edit_inventory")  # pricing.http.domain_read_actions("loans")
_ITEM_ACTIONS = ("edit_inventory", "manage_machines", "manage_bookings", "view_finance", "manage_makerspace")  # pricing.http
_EDIT = (("all", ("edit_inventory",)),)
_PROC_BASE = tuple("base:" + a for a in ("manage_makerspace", "edit_inventory", "manage_printing"))  # procurement.access.viewable_kinds
_HW_ITEM = (("area_object", _PROC_BASE + ("area:edit_inventory",)),)  # hardware stream: a printing-only role cannot see the item

ROWS = (
    (_P + "views_ledger", "LedgerEntryListView", "POST", _FIN_OR_INV),
    (_P + "views_ledger", "LedgerEntryDetailView", "GET", _ENTRY),
    (_P + "views_ledger", "LedgerEntryVoidView", "POST", _ENTRY),
    (_P + "views_ledger", "ReceiptUrlView", "GET", _ENTRY),
    (_P + "views_event_linked_finance", "EventLinkedFinanceView", "GET", (("area_object", tuple("base:" + a for a in _FIN_BASE) + ("area:manage_events", "area:view_finance")),)),
    (_P + "views_reconciliation", "PaymentListView", "GET", (("all", ("view_finance",)),)),
    (_P + "views_reconciliation", "PaymentMarkOfflineView", "POST", (("any_except", ("record_payment", "manage_makerspace")),)),
    (_P + "views_reconciliation", "PaymentBulkMarkOfflineView", "POST", (("any_except", ("record_payment", "manage_makerspace")),)),
    (_P + "views_reconciliation", "PaymentWaiveView", "POST", (("any_except", ("manage_makerspace",)),)),
    (_P + "views_reconciliation", "PaymentBulkWaiveView", "POST", (("any_except", ("manage_makerspace",)),)),
    (_P + "views_reconciliation", "PaymentSettlementAmendView", "POST", _CASH),
    (_P + "views_refunds", "PaymentRefundView", "POST", (("any_except", ("issue_request",)),)),  # subject authority of a loan deposit
    (_P + "views_refunds_offline", "PaymentOfflineRefundView", "POST", _LOAN_MONEY_OUT),  # 1290 sweep: conceal payments outside cash scope; backend/apps/payments/views_refunds_offline.py:54-62
    (_P + "views_refunds_offline", "PaymentDepositReleaseView", "POST", _LOAN_MONEY_OUT),  # 1290 sweep: use the same scoped loan-deposit lookup; backend/apps/payments/views_refunds_offline.py:54-62,85-86
    (_P + "views_refunds_offline", "PaymentRefundAmendView", "POST", _LOAN_MONEY_OUT),  # 1290 sweep: conceal the payment before receipt amendment; backend/apps/payments/views_refunds_offline.py:100-108
    (_P + "views_area_queue", "AreaClaimConfirmView", "POST", _MEMBERSHIP_OWNER),
    (_P + "views_area_queue", "AreaClaimRejectView", "POST", _MEMBERSHIP_OWNER),
    (_P + "views_area_queue", "AreaReminderView", "POST", _MEMBERSHIP_OWNER),
    (_P + "views_area_queue", "AreaPayLinkView", "POST", (("area_object", tuple("base:" + a for a in _AREA_QUEUE) + ("area:view_finance",)),)),  # a gift: finance-only (FINANCE_ONLY)
    (_P + "views_documents", "StaffDocumentListView", "GET", (("any", _AREA_QUEUE), ("filter", ("view_finance",)))),
    (_P + "views_documents", "StaffDocumentGrantView", "GET", _MEMBERSHIP_OWNER),
    (_P + "views_refund_cases", "RefundCaseDetailView", "GET", _CASE_READ),
    (_P + "views_refund_cases", "RefundCaseApproveView", "POST", _CASE_DECIDE),
    (_P + "views_refund_cases", "RefundCaseDeclineView", "POST", _CASE_DECIDE),
    # Final integration: the batch decision runs the single-row decision per id; a role with a refund-queue base action that
    # cannot decide this charge passes `require_queue` and then fails the batch (409 bulk_failed), it is not hidden (404).
    ("apps.admin_api.bulk_decisions", "RefundCaseBulkDecideView", "POST",
     (("area_object", _CASE_BASE + ("area:manage_bookings", "hidden_as:409:bulk_failed")),)),
    ("apps.admin_api.views_membership_refunds", "RefundCaseMembershipSuggestionView", "GET", _CASE_READ),
    (_P + "views_pricing", "PricingDefaultView", "GET", (("filter", _PRICING_READ),)),
    (_P + "views_pricing", "PricingDefaultView", "PUT",
     (("filter", _PRICING_READ), ("settings_authority", ("inventory", "pricing.loans")))),
    (_P + "views_pricing", "PricingImpactView", "POST", (("filter", _PRICING_READ),)),
    (_P + "views_pricing_items", "PriceOverrideView", "GET", (("area_object", tuple("base:" + a for a in _ITEM_ACTIONS) + ("area:edit_inventory", "area:view_finance")),)),
    (_P + "views_pricing_items", "PriceOverrideView", "PUT", (("area_object", tuple("base:" + a for a in _ITEM_ACTIONS) + ("area:edit_inventory",)),)),
    ("apps.shop.views_staff_catalogue", "ShopSettingsView", "PATCH",
     (("filter", ("view_shop",)), ("settings_authority", ("shop", "shop_policy_text")))),
    ("apps.procurement.views_vendors", "ToBuyMarkBoughtView", "POST", _HW_ITEM),
    ("apps.procurement.views_move", "ToBuyMoveToInventoryView", "POST", _HW_ITEM),
    ("apps.procurement.views_move", "ToBuyMoveToPrintingView", "POST", (("area_object", _PROC_BASE + ("area:manage_printing",)),)),
    # 593: the refusal-shaping pre-gate (`can(manage_machines)` else stream holder with authority on the source machine) is conditional,
    # so the derivation can no longer read it; the authority is unchanged: manage_machines or a per-machine grant on the source machine.
    ("apps.procurement.views_move", "ToBuyRefillConsumableView", "POST", (("machine", ("manage_machines",)),)),
    ("apps.procurement.views_receipts", "ToBuyReceiptListCreateView", "GET", (("area_object", _PROC_BASE + ("area:manage_makerspace", "area:edit_inventory")),)),
    ("apps.procurement.views_receipts", "ToBuyReceiptListCreateView", "POST", _HW_ITEM),
    ("apps.procurement.views_receipts", "ToBuyReceiptPresignView", "POST", _HW_ITEM),
    ("apps.procurement.views_receipts", "ToBuyReceiptUrlView", "GET", (("area_object", _PROC_BASE + ("area:manage_makerspace", "area:edit_inventory")),)),
    ("apps.procurement.views_receipts", "ToBuyReceiptDeleteView", "DELETE", _HW_ITEM),
    ("apps.warranty.views_documents", "WarrantyDocumentCreateView", "GET POST", _EDIT),
    ("apps.warranty.views_documents", "WarrantyDocumentPresignView", "POST", _EDIT),
    ("apps.warranty.views_documents", "WarrantyDocumentUrlView", "GET", _EDIT),
    ("apps.warranty.views_documents", "WarrantyDocumentDeleteView", "DELETE", _EDIT),
)
