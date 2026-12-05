"""R5 lane B shard 01: pricing, loan charges, finance, refund policies, tax, shop images, containers, transfers.

Every row is read from the handler's real gate and decided per 593 (standing without the action is 403 after the
surface's own switch; no standing is 404). Product fixes made for these rows (593(1), 404 -> 403 for standing):
`payments/pricing/http.space_for` (+ `before=` switches at its callers), `payments/views_loan_charges._request`,
`payments/l5_gates.finance_space`, `payments/views_refund_policies._space`, `operations/views_containers.ContainerDetailView`,
`maintenance/views_overdue.OverdueMaintenanceListView`.
Only the Space Manager holds money and settings actions (fixed_roles matrix), so the money rows are admitted for it alone.
"""
_FIN = ("view_finance", "edit_inventory", "manage_machines", "manage_bookings", "manage_events", "manage_shop",
        "manage_donations")  # finance_scope: VIEW_FINANCE plus every DOMAIN_ACTIONS value (finance_view.any)
_PRICING = (("filter", ("manage_makerspace", "view_finance")),)  # makerspaces_for_actions group
_LOAN_READ = (("any", ("return_request", "issue_request", "view_finance")),)
_RETURN = (("all", ("return_request",)),)
_P = "apps.payments."
_O = "apps.operations."

ROWS = (
    (_P + "views_pricing", "PricingCurrencyView", "GET PUT", _PRICING),
    (_P + "views_pricing", "RentalTimingView", "GET PUT",
     (("filter", ("manage_makerspace", "view_finance", "edit_inventory")),)),
    (_P + "views_pricing_discounts", "DiscountListView", "GET POST", _PRICING),
    (_P + "views_pricing_discounts", "DiscountDetailView", "PATCH", _PRICING),
    (_P + "views_pricing_discounts", "DiscountArchiveView", "POST", _PRICING),
    (_P + "views_loan_charges", "LoanChargesView", "GET", _LOAN_READ),
    (_P + "views_loan_charges", "LoanFeeWaiverView", "GET", _LOAN_READ),
    (_P + "views_loan_charges", "LoanFeeWaiverView", "POST", _RETURN),
    (_P + "views_loan_charges", "LoanFeeWaiverRevokeView", "POST", _RETURN),
    (_P + "views_loan_charges", "AccountabilityChargeView", "POST", _RETURN),
    (_P + "views_finance", "FinanceSummaryView", "GET", (("any", _FIN),)),
    (_P + "views_finance", "EventFinanceView", "GET", (("any", _FIN), ("any", ("view_finance", "manage_events")))),
    (_P + "views_finance", "EventBudgetView", "PUT", (("any", _FIN), ("any", ("manage_events", "record_payment")))),
    (_P + "views_ledger", "FinanceAccessView", "GET", (("any", _FIN),)),
    (_P + "views_ledger", "LedgerEntryListView", "GET", (("any", _FIN),)),
    (_P + "views_ledger", "OpeningBalanceView", "GET", (("all", ("view_finance",)),)),
    (_P + "views_ledger", "OpeningBalanceView", "PUT", (("all", ("view_finance",)), ("all", ("record_payment",)))),
    (_P + "views_refund_policies", "RefundPolicyListView", "GET",
     (("filter", ("manage_makerspace", "view_finance", "manage_events", "manage_bookings", "manage_members")),)),
    (_P + "views_refund_policies", "RefundPolicyDetailView", "PUT DELETE", (("filter", ("manage_makerspace",)),)),
    (_P + "views_refund_policies", "RefundPlanPolicyView", "PUT DELETE", (("filter", ("manage_makerspace",)),)),
    (_P + "views_tax", "TaxSettingsView", "PUT", (("all", ("view_finance",)),)),
    ("apps.shop.views_staff_images", "ShopProductImageView", "POST PUT DELETE", (("filter", ("manage_shop",)),)),
    (_O + "views_containers", "ContainerListCreateView", "POST", (("all", ("manage_qr",)),)),
    (_O + "views_containers", "ContainerDetailView", "GET", (("all", ("view_inventory",)),)),
    (_O + "views_containers", "ContainerDetailView", "PATCH", (("all", ("manage_qr",)),)),
    (_O + "views_transfers", "StockTransferListCreateView", "POST", (("all", ("edit_inventory",)),)),
    ("apps.maintenance.views_overdue", "OverdueMaintenanceListView", "GET", (("all", ("manage_machines",)),)),
    ("apps.makerspaces.website_settings_views", "WebsiteOriginsView", "GET PUT", (("all", ("manage_makerspace",)),)),
)
