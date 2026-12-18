"""One before/at/after probe builder for reviewed instant-boundary contracts.

Decisions 573/576 require independent outcomes, not expectations calculated by
the function under test. Callers supply three literal Probe outcomes and bind
the actual signature's clock argument (or inject its clock). Empty input is
valid; it never makes a clock-driven operation inapplicable under decision 581.
"""
from dataclasses import replace
from datetime import timedelta

from tests.census.scenarios_census_D04 import EDGE


def edge_probes(boundary, outcomes, bind):
    """Bind reviewed arguments at three instants without deriving the oracle."""
    assert boundary.tzinfo is not None and boundary.utcoffset() is not None
    assert len(outcomes) == 3, "Supply independent before/at/after outcomes."
    for delta, outcome in zip((-EDGE, timedelta(), EDGE), outcomes, strict=True):
        values = bind(boundary + delta)
        assert not outcome.values.keys() & values.keys(), "Ambiguous probe argument binding."
        yield replace(outcome, values={**outcome.values, **values})
