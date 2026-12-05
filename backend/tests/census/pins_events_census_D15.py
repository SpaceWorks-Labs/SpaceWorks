"""Events-lane remainder (decisions 614/619 scope): events writers with no direct/entrypoint notify path, pinned EXACTLY.

EMPTY since decision 626: all 211 were classified by family (notify / audit-only M1-M6 / internal) in families_events_*_census_D15.py.

The events lane is still changing these entry points. Each identity is one frozen writer; a new, removed or reclassified
events writer fails the guard until it is dispositioned. Everything outside apps/events is classified by family.
"""
PINS = frozenset()
