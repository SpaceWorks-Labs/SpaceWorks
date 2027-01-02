"""INTEGRATE-4: feature-lane time operations with no executable boundary proof yet; frozen missing proofs, NOT product defects."""
GAPS = {
    'apps/events/badge_live_fields.py::event_clock': ('11097f8fd0ceaa2b632657b58b80d50430d11a0395d16d56a88053570327f8a7', 'CENSUS-D04-PROOF-9513', 'No executable DST/month/year boundary adapter; signals: call:ZoneInfo. (Product tests cover it: tests/event_designs, DST pair, date line, empty and invalid timezone fallback.)'),
}
