"""Which money tables a one-space restore keeps exactly as they are live (decision 2202).

Money that moved is a fact about the outside world: a bank transfer, a card payment or a
printed receipt does not un-happen because a space goes back to last night's backup. So
every money RECORD stays live, together with the rows it cannot exist without. An
archived row is inserted only when the live table lost it.

Only how a space is SET UP to charge rolls back, and rows that belong to one event or
loan. ``ROLLED_BACK_MONEY`` names each with its reason; a test refuses a payments, shop
or reimbursement table that is in neither list.
"""

# Label -> the field that says when the record was made ("" when only its parent does).
MONEY_RECORDS = {
    "payments.Payment": "created_at",
    "payments.ManualSettlement": "created_at",
    "payments.Refund": "created_at",
    "payments.RefundCase": "created_at",
    "payments.PaymentDocument": "issued_at",
    "payments.PaymentClaim": "created_at",
    "payments.SettlementConfirmation": "created_at",
    "payments.PaymentCaptureFlag": "flagged_at",
    "payments.PaymentDispute": "opened_at",
    "payments.PaymentDisputeEvent": "recorded_at",
    "payments.LoanFeeWaiver": "created_at",
    "payments.LedgerEntry": "created_at",
    "payments.OpeningBalance": "set_at",
    "payments.EventFinanceBudget": "set_at",
    "payments.DonationPledge": "created_at",
    "payments.Donation": "created_at",
    "payments.SponsorshipCharge": "created_at",
    "payments.EventPayoutObligation": "created_at",
    "payments.EventPayoutObligationRevision": "created_at",
    "payments.EventPayeeRevision": "created_at",
    "payments.EventPayeeReview": "created_at",
    "payments.EventPayoutEntry": "recorded_at",
    "payments.PayoutEligibility": "created_at",
    "payments.PayoutHold": "created_at",
    "payments.FinanceAttachment": "created_at",
    "payments.ReceiptUse": "",
    "payments.ReceiptAllocation": "",
    "payments.ReceiptAllocationOverride": "created_at",
    "shop.ShopCashSession": "opened_at",
    "shop.ShopOrder": "created_at",
    "shop.ShopOrderLine": "",
    "shop.ShopOrderReturn": "created_at",
    "shop.ShopCheckoutHold": "created_at",
    "shop.ShopStockMovement": "created_at",
}
# Kept because a money record above needs them, or because going back would reuse a number.
MONEY_PARENTS = (
    "payments.DocumentNumberCounter",
    "payments.DonationCampaign", "payments.DonorTaxDetail",
    "payments.SponsorTier", "payments.Sponsor", "payments.SponsorPerk",
    "payments.FinanceRetentionPolicy", "payments.FinanceRetentionPolicyRevision",
    "shop.ShopProduct", "shop.ShopVariant", "shop.ShopKitComponent",
)
# What a kept payment bought or paid out (decision 2239): kept with it, never split from it.
SUBJECT_RECORDS = (
    "events.EventOrder", "events.EventOrderLine", "events.EventOrderSeat", "events.EventOrderDue",
    "events.EventCheckoutHold",
    "events.HackathonPrizePayout", "events.HackathonPrizeOutcome",
    "makerspaces.MembershipTerm", "makerspaces.MembershipTermStatusEvent",
    "makerspaces.MembershipFreeze",  # ending a pause already moved the live term; it must not move twice
    "makerspaces.VolunteerCredit",  # a credit that paid part of a kept charge must not be spendable again
)
# A kept record that means nothing without its parent, and leaves with it.
LEAVES_WITH_PARENT = frozenset({"payments.LoanFeeWaiver", *SUBJECT_RECORDS})
# A part that cannot stay takes the whole record along: an order never loses one of its lines.
PART_OF = {"events.EventOrderLine": "order"}
# Links a kept record can lose although deleting the target is refused while the space is in use.
CLEARED_LINKS = frozenset({("shop.ShopVariant", "linked_product")})

_SETUP = "how the space is set up to charge, not money that moved"
_EVENT = "belongs to an event, which rolls back; money that moved for it is kept in payments"
ROLLED_BACK_MONEY = {
    "payments.DonationSettings": _SETUP,
    "payments.EventMoneySettings": _SETUP,
    "payments.MakerspaceBillingSettings": _SETUP,
    "payments.MakerspacePaymentSettings": _SETUP,
    "payments.MakerspaceTaxSettings": _SETUP,
    "payments.PriceDiscount": _SETUP,
    "payments.PriceOverride": _SETUP,
    "payments.PricingDefault": _SETUP,
    "payments.PricingDefaultLine": _SETUP,
    "payments.RefundPolicy": _SETUP,
    "shop.ShopSettings": _SETUP,
    "payments.SponsorEventLink": _EVENT,
    "shop.ShopEventOffer": _EVENT,
}
# The approval workflow for travel and grant claims. What was owed and paid is kept above.
ROLLED_BACK_MONEY_APPS = {"event_reimbursements": _EVENT}
