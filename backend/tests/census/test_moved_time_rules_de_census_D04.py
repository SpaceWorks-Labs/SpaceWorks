"""Time proofs of lots D and E functions that no longer read a clock themselves.

Their census keys are gone from the source inventory, so they are no longer registry cases. The behaviour they proved
through those functions is still worth holding, so each runs here on the same five dates.
"""
from importlib import import_module

import pytest

from tests.census.scenarios_census_D04 import SCENARIOS

_SHARDS = ("round11_r16_13", "round11_r16_04", "round11_r18_01", "round11_op_03", "round11_r22a_06",
           "round11_r22b_03", "round11_r24b_06", "round11_fxred9_refunds", "round11_r24a_19")
_MODULES = [import_module(f"tests.census.{shard}_census_D04") for shard in _SHARDS]


def _params():
    for module in _MODULES:
        for operation, proof in module.MOVED_CASES.items():
            marks = [pytest.mark.django_db] if operation in module.MOVED_DATABASE else []
            for scenario in SCENARIOS:
                yield pytest.param(proof, scenario, marks=marks, id=f"{operation}-{scenario.name}")


@pytest.mark.parametrize("proof, scenario", _params())
def test_moved_lot_de_time_rule(proof, scenario, monkeypatch):
    proof(scenario, monkeypatch)
