"""Frozen missing behavioral proofs for the DEEP-UX-5 Requests hub (decision 945); these entries are NOT product defects.

Behaviour is covered by tests/completeness/test_requests_hub_dux5.py (pagination, overdue, ordering, filters); no
DST/month/year boundary adapter exists yet. Day-granular deadlines are judged on `to_local(space, now).date()`.
"""
GAPS = {
    'apps/operations/requests_hub/listing.py::build_hub': ('0ba4123811ad6745ad74e166eca47db76132a3c032c4f069d74c617ffb6b2736', 'CENSUS-D04-PROOF-9501', 'No executable DST/month/year boundary adapter; signals: call:date, call:now, call:to_local.'),
    'apps/operations/requests_hub/listing.py::_collect': ('4c5b97e2affe4e2f3088d06e4a39ba84424f61cce2f7a35845db166a8b403c26', 'CENSUS-D04-PROOF-9502', 'No executable DST/month/year boundary adapter; signals: temporal-comparison.'),
    'apps/operations/requests_hub/registry.py::hub_row': ('57309e67fef567d2faaab5ec6151aa71ffc4bcc5654d1e54c2da9734ef6e097e', 'CENSUS-D04-PROOF-9503', 'No executable DST/month/year boundary adapter; signals: temporal-comparison.'),
    'apps/operations/requests_hub/sources_events.py::_registrations': ('17209c9f8400219a60e4ff290b3c7e2f85ac786a7d41db0b3bdec7679b28c714', 'CENSUS-D04-PROOF-9504', 'No executable DST/month/year boundary adapter; signals: query:ends_at__gte.'),
}
