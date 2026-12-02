"""Pinned route sets of the money sweep (``test_flow_money_matrix_1_0_0``); a new route or a changed gate order forces a decision."""

# Routes whose empty-body probe cannot tell the roles apart: the object id or the body is validated BEFORE the permission
# check, so the Space Manager and a plain member get the same 400/404. The sweep proves nothing for them; the matrix cites
# other evidence (``test_payment_routes_roles_and_foreign_ids_with_real_rows`` and earlier suites). The set is pinned so a
# new route, or a route that changes order, forces a decision.
UNPROVEN = frozenset({
    "admin-makerspace-hosting-invoice-checkout", "admin-makerspace-hosting-invoices", "finance-event-payee-request-correction", "finance-event-payee-reveal",
    "finance-event-payee-verify", "finance-event-payout-acknowledge-eligibility", "finance-event-payout-amend",
    "finance-event-payout-cancel", "finance-event-payout-export", "finance-event-payout-hold", "finance-event-payout-record",
    "finance-event-payout-release-hold", "loan-accountability-charge", "loan-fee-waiver-revoke", "loan-fee-waivers",
    "paid-claim-confirm", "paid-claim-reject", "payment-area-claim-confirm", "payment-area-claim-reject",
    "payment-area-pay-link", "payment-area-reminder", "payment-deposit-release", "payment-pay-link",
    "payment-reconciliation-bulk-mark-offline", "payment-reconciliation-bulk-waive", "payment-reconciliation-mark-offline",
    "payment-reconciliation-refund", "payment-reconciliation-refund-offline", "payment-reconciliation-waive",
    "payment-refund-amend", "payment-settlement-amend", "pricing-discount", "pricing-discount-archive", "pricing-override", "refund-case-approve", "refund-case-decline", "finance-entry-void", "finance-event-budget",
    "refund-policy-detail", "refund-policy-plan", "settlement-confirm", "settlement-reject"})
# Tenancy needs more than the roles proof: a real home object, so the home Space Manager is not answered 404 as well.
# These routes need a real object (a sponsor, a donation, a payout ...) the sweep does not seed; their foreign-vs-missing
# cells are proven in the module's own tests or stay open in the matrix. Pinned like UNPROVEN.
TENANCY_UNPROVEN = frozenset({
    "admin-donation-campaign", "admin-donation-cancel", "admin-donation-claim-confirm",
    "admin-donation-claim-reject", "admin-donation-pledge", "admin-donation-receipt-reissue",
    "admin-donation-return", "admin-makerspace-hosting-invoice-checkout", "admin-makerspace-hosting-invoices",
    "admin-sponsor", "admin-sponsor-archive", "admin-sponsor-charge-return", "admin-sponsor-charges",
    "admin-sponsor-event-link", "admin-sponsor-event-links", "admin-sponsor-logo", "admin-sponsor-perk-fulfil",
    "admin-sponsor-restore", "admin-sponsor-tier", "finance-entry-void", "finance-event-budget",
    "finance-event-payee-request-correction", "finance-event-payee-reveal", "finance-event-payee-verify",
    "finance-event-payout-acknowledge-eligibility", "finance-event-payout-amend", "finance-event-payout-cancel",
    "finance-event-payout-export", "finance-event-payout-hold", "finance-event-payout-record",
    "finance-event-payout-release-hold", "loan-accountability-charge", "loan-fee-waiver-revoke", "loan-fee-waivers",
    "paid-claim-confirm", "paid-claim-reject", "payment-area-claim-confirm", "payment-area-claim-reject",
    "payment-area-pay-link", "payment-area-reminder", "payment-deposit-release", "payment-pay-link",
    "payment-reconciliation-bulk-mark-offline", "payment-reconciliation-bulk-waive",
    "payment-reconciliation-mark-offline", "payment-reconciliation-refund", "payment-reconciliation-refund-offline",
    "payment-reconciliation-waive", "payment-refund-amend", "payment-settlement-amend", "pricing-discount",
    "pricing-discount-archive", "pricing-override", "refund-case-approve", "refund-case-decline",
    "refund-policy-detail", "refund-policy-plan", "settlement-confirm", "settlement-reject"})
# Routes whose gate answers an account holder with no staff track 403 (a permission class) rather than the no-standing
# 404 of 733; both refuse and write nothing, the status differs per route family (RECOVER-MONEY, decision recorded).
COMMUNITY_FORBIDDEN = frozenset({
    "admin-donation-campaign", "admin-donation-campaigns", "admin-donation-cancel", "admin-donation-claim-confirm",
    "admin-donation-claim-reject", "admin-donation-pledge", "admin-donation-receipt-reissue",
    "admin-donation-return", "admin-donation-settings", "admin-donations", "admin-shop-cash-sessions",
    "admin-shop-event-offer", "admin-shop-pos-quote", "admin-shop-pos-sale", "admin-shop-products",
    "admin-shop-settings", "admin-sponsor", "admin-sponsor-archive", "admin-sponsor-charge-return",
    "admin-sponsor-charges", "admin-sponsor-event-link", "admin-sponsor-event-links", "admin-sponsor-logo",
    "admin-sponsor-perk-fulfil", "admin-sponsor-perks", "admin-sponsor-restore", "admin-sponsor-tier",
    "admin-sponsor-tiers", "admin-sponsors"})
# Families that legitimately hold the action (their own area's spending, rental timing, price impact of lending).
HOLDS = {("finance-entries", "inventory_manager"), ("finance-entries", "machine_manager"), ("finance-entries", "event_manager"),
         ("finance-receipt-upload", "inventory_manager"), ("finance-receipt-upload", "machine_manager"),
         ("finance-receipt-upload", "event_manager"), ("pricing-impact", "inventory_manager"),
         ("pricing-rental-timing", "inventory_manager")}

# Member routes that carry an object id besides the makerspace: the sweep has no real object to address, so the home
# member also gets a 404 and the foreign-vs-missing equality has no home control. Pinned so a new route forces a decision.
MEMBER_UNPROVEN = frozenset({
    "member-event-receipt-file-complete", "member-event-receipt-file-create", "member-event-receipt-file-detail",
    "member-event-reimbursement", "member-event-reimbursement-award-accept",
    "member-event-reimbursement-award-decline", "member-event-reimbursement-claim",
    "member-event-reimbursement-claim-appeal", "member-event-reimbursement-claim-submit",
    "member-event-reimbursement-request-submit", "member-event-reimbursement-request-withdraw", "member-paid-claim",
    "member-payment-checkout", "member-payment-mobile-intent", "member-pledge", "member-refund-request",
    "member-refund-withdraw"})
