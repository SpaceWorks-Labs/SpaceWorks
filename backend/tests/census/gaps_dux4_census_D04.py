"""Frozen missing behavioral proofs for the DEEP-UX-4 bookings-queue time windows (decision 945); these entries are NOT product defects.

Behaviour is covered by tests/bookings/test_queue_windows_dux4.py; no DST/month/year boundary adapter exists yet.
The `today` window's date extraction is a derived static exemption (to_local -> local_day_bounds, the canonical pattern).
"""
GAPS = {
    'apps/bookings/queue_filters.py::queue_window': ('3755e1001eeb099a90adf653f8ad2795f41d6418d8b542512ef35700267ae180', 'CENSUS-D04-PROOF-9401', 'No executable DST/month/year boundary adapter; signals: call:now, call:to_local, call:local_day_bounds, call:timedelta, query:ends_at__gte, query:ends_at__lt, query:starts_at__lt.'),
}
