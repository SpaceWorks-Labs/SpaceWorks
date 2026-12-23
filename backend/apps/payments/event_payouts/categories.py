"""Travel reimbursement categories, owned by core payments.

Core payouts must import nothing from the removable event_reimbursements app (separability), so the
closed category list lives here and that app re-exports it.
"""

TRAVEL_REIMBURSEMENT_CATEGORIES = ('rail', 'air', 'bus', 'ground_transport', 'lodging')
