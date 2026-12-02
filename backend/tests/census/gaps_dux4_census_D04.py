"""Frozen missing behavioral proofs for the DEEP-UX-4 bookings-queue time windows (decision 945); these entries are NOT product defects.

Behaviour is covered by tests/bookings/test_queue_windows_dux4.py; no DST/month/year boundary adapter exists yet.
The `today` window's date extraction is a derived static exemption (to_local -> local_day_bounds, the canonical pattern).
"""
GAPS = {
    'apps/bookings/queue_filters.py::queue_window': ('b7cd82729e27d92fa0d1855138b04ca60eae7c87ffd9142045e28c8a8e3fc0a6', 'CENSUS-D04-PROOF-9401', 'No executable DST/month/year boundary adapter; signals: call:now, call:to_local, call:local_day_bounds, call:timedelta, query:ends_at__gte, query:ends_at__lt, query:starts_at__lt.'),
}
