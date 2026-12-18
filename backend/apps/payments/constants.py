"""Shared ledger statuses and billing document limits."""

PAYMENT_PAID_ONLINE = "paid_online"
PAYMENT_PAID_OFFLINE = "paid_offline"
PAYMENT_WAIVED = "waived"

# Refunds and money-received reports require an actual payment. Admission and
# fulfillment can also proceed once a waiver removes the obligation.
PAID_PAYMENT_STATUSES = (PAYMENT_PAID_ONLINE, PAYMENT_PAID_OFFLINE)
PAID_OR_WAIVED_PAYMENT_STATUSES = (*PAID_PAYMENT_STATUSES, PAYMENT_WAIVED)

# The same PDF is produced, validated, stored and later streamed.
MAX_BILLING_PDF_BYTES = 5 * 1024 * 1024

# Provider IDs stored on charges and used to dispatch the optional online rail.
STRIPE = "stripe"
RAZORPAY = "razorpay"
UNCLAIMED = "unclaimed"
ONLINE_PAYMENT_PROVIDERS = (STRIPE, RAZORPAY)
