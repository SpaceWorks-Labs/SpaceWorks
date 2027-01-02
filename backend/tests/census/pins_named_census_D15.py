"""Named non-events pins: writers that send or decide something for another person with NO behavioural proof found.

Each is listed with the exact gap. They are real follow-ups, not classifications; the guard keeps the set exact.
"""
PINS = {}

# Event keys reached by a direct/via-entrypoint notify writer for which no behavioural test is cited
# (tests/census/event_proofs_census_D15.json). Exact set: a key proved later must leave this list, a key newly reached
# without proof must join it. Empty since decision 626: the last 25 (apps/events) each got a once/none test.
# stage_promoted: tests/submit_content_local/test_stage_phase2.py promotes a team, but not with shortlist_email on.
UNPROVED_EVENTS = frozenset({"stage_promoted"})
