"""Producer joins of the events added after the reading (read on 1 January)."""
PRODUCERS = (
    (('events', 'reimbursement.deadline_failed'), ('apps/event_reimbursements/notices.py::enqueue_locked', 'apps/event_reimbursements/queue_notices.py::enqueue_locked')),
    (('members', 'guardian_consent_ended'), ('apps/makerspaces/notifications_guardian.py::mail_ended', 'apps/makerspaces/notifications_guardian.py::notify_ended')),
    (('members', 'lost_found_claim_declined'), ('apps/makerspaces/notifications_lost_found.py::notify_closed_claim', 'apps/makerspaces/notifications_lost_found.py::notify_declined_claim')),
    (('members', 'member_capability_changed'), ('apps/makerspaces/notifications_capability.py::notify_changed',)),
    (('payments', 'price_drop_settled'), ('apps/payments/price_drop/notices.py::notify_settled',)),
    (('platform', 'platform.hosting_invoice_payment_failed'), ('apps/managed_hosting/billing_notices.py::notify',)),
    (('platform', 'platform.hosting_invoice_refund_made'), ('apps/managed_hosting/billing_notices.py::notify',)),
)
