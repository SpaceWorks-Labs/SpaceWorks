"""Frozen missing behavioral proofs for the DEEP-UX-1 request-queue filters (decision 945); these entries are NOT product defects.

Behaviour is covered by tests/hardware_requests/test_queue_filters_dux1.py; no DST/month/year boundary adapter exists yet.
"""
GAPS = {
    'apps/hardware_requests/queue_filters.py::RequestQueueFilter._created_range': ('9f63d2b6e5c6d19f821c65d7859a04cc22cc8e32dbab5b442d2646388afc2a4e', 'CENSUS-D04-PROOF-9101', 'No executable DST/month/year boundary adapter; signals: call:local_day_bounds.'),
    'apps/hardware_requests/queue_filters.py::RequestQueueFilter._due': ('b608db8c01b10f771ff5d301f7a605dd2950f3282ac82bc9ff6c4f041e1ca2b8', 'CENSUS-D04-PROOF-9102', 'No executable DST/month/year boundary adapter; signals: call:now, name, query:return_due_at__gte, query:return_due_at__lt, temporal-comparison.'),
}
