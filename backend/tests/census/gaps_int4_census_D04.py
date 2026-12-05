"""INTEGRATE-4: feature-lane time operations with no executable boundary proof yet; frozen missing proofs, NOT product defects."""
GAPS = {
    'apps/events/badge_live_fields.py::event_clock': ('502d937c913cfcdc0ce983f720ea216b8b8b42fe857aee7d2fe6f2d6fce0f969', 'CENSUS-D04-PROOF-9513', 'No executable DST/month/year boundary adapter; signals: call:ZoneInfo. (Product tests cover it: tests/event_designs, DST pair, date line, empty and invalid timezone fallback.)'),
}
