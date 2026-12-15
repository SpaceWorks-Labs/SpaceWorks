"""Frozen missing behavioral proofs for the DEEP-UX-5 Requests hub (decision 945); these entries are NOT product defects.

Behaviour is covered by tests/completeness/test_requests_hub_dux5.py (pagination, overdue, ordering, filters); no
DST/month/year boundary adapter exists yet. Day-granular deadlines are judged on `to_local(space, now).date()`.
"""
GAPS = {
    'apps/operations/requests_hub/listing.py::build_hub': ('1b95044b730296199feb317a29323fd16b825663cfffae36820a9b2c9c1c1e89', 'CENSUS-D04-PROOF-9501', 'No executable DST/month/year boundary adapter; signals: call:date, call:now, call:to_local.'),
    'apps/operations/requests_hub/listing.py::_collect': ('667089e349100bd4a7a03cfb5bab4aabec579cb354b7437ffddda89a33196902', 'CENSUS-D04-PROOF-9502', 'No executable DST/month/year boundary adapter; signals: temporal-comparison.'),
    'apps/operations/requests_hub/registry.py::hub_row': ('b56254a534b36c19c8dadcff612441d301f9741effca650cf6534acc09e97441', 'CENSUS-D04-PROOF-9503', 'No executable DST/month/year boundary adapter; signals: temporal-comparison.'),
    'apps/operations/requests_hub/sources_events.py::_registrations': ('28f707af7ea9aa2e8c5184d618cd4ca1694077b2ac6ac9dd0394a5be555a6582', 'CENSUS-D04-PROOF-9504', 'No executable DST/month/year boundary adapter; signals: query:ends_at__gte.'),
}
