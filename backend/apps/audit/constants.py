"""Durable audit action IDs and verification result counters."""

VERIFICATION_COUNT_FIELDS = (
    "row_count",
    "mac_valid_count",
    "unattested_count",
    "mac_invalid_count",
    "mac_unavailable_count",
    "unbatched_count",
    "local_batch_verified_count",
    "batch_invalid_count",
    "batch_unavailable_count",
    "externally_anchored_count",
)

REQUEST_ISSUED_ACTION = "request.issued"
REQUEST_RETURNED_ACTION = "request.returned"
REQUEST_PARTIALLY_RETURNED_ACTION = "request.partially_returned"
REQUEST_CLOSED_WITH_ISSUE_ACTION = "request.closed_with_issue"
PAYMENT_PAID_OFFLINE_ACTION = "payment.paid_offline"
PAYMENT_WAIVED_ACTION = "payment.waived"
BOOKING_EVENT_ROOM_CANCELLED_ACTION = "booking.cancelled_event_room_confirmed"
EVENT_TEAM_PAYMENT_DUE_ACTION = "event.team.payment_due"
