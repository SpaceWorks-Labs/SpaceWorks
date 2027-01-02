"""Which Razorpay events and refund states mean what here (used by `razorpay`)."""

# Only these mean "the money is captured". `payment.authorized` deliberately does NOT:
# an authorised-but-uncaptured payment is not settled, and treating it as paid would
# mark a charge complete for money that can still fail to arrive.
PAID_EVENTS = frozenset({"payment_link.paid", "order.paid", "payment.captured"})
# Razorpay refund statuses, normalised to the three the Refund row knows. `created`
# and `pending` both mean "accepted, money not yet back"; only `processed` is final.
REFUND_STATUSES = {
    "processed": "succeeded",
    "pending": "pending",
    "created": "pending",
    "failed": "failed",
}
