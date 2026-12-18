"""Frozen missing behavioral proofs for the DEEP-UX-1 request-queue filters (decision 945); these entries are NOT product defects.

Behaviour is covered by tests/hardware_requests/test_queue_filters_dux1.py; no DST/month/year boundary adapter exists yet.
"""
GAPS = {
    'apps/hardware_requests/queue_filters.py::RequestQueueFilter._created_range': ('7f0b451ec444110761785f25ca075212843cf726c1ddf9dfeb72aba8bcfee41f', 'CENSUS-D04-PROOF-9101', 'No executable DST/month/year boundary adapter; signals: call:local_day_bounds.'),
    'apps/hardware_requests/queue_filters.py::RequestQueueFilter._due': ('066f6a6a1176850aa94b0c25b601025249e8ba425f1cafbd67f60e12832df9e7', 'CENSUS-D04-PROOF-9102', 'No executable DST/month/year boundary adapter; signals: call:now, name, query:return_due_at__gte, query:return_due_at__lt, temporal-comparison.'),
}
