"""Time proofs of functions that no longer read a clock themselves.

Their census keys are gone from the source inventory, so they are no longer registry cases. The behaviour they proved
through those functions is still worth holding, so each runs here on the same five dates.
"""
from importlib import import_module

import pytest

from tests.census.scenarios_census_D04 import SCENARIOS

_SHARDS = ("round11_ad_02", "round11_cs_02", "round11_cs_05", "round11_el_02", "round11_el_05", "round11_fxred9_lifecycle",
           "round11_r14_02", "round11_r22a_18", "round11_r22b_12", "round11_r23_13", "round11_r23_16", "round11_r24a_04",
           "round11_r24a_25", "round11_r25_04", "round11_r28_16", "round11_r30_02", "round11_r30_05", "round11_r32b_08",
           "round11_r32d_05", "round11_r35_01", "round11_r36_07", "round11_r7_01", "round6_627")
_MODULES = [import_module(f"tests.census.{shard}_census_D04") for shard in _SHARDS]


def _params():
    for module in _MODULES:
        for operation, proof in module.MOVED_CASES.items():
            marks = [pytest.mark.django_db] if operation in module.MOVED_DATABASE else []
            for scenario in SCENARIOS:
                yield pytest.param(proof, scenario, marks=marks, id=f"{operation}-{scenario.name}")


@pytest.mark.parametrize("proof, scenario", _params())
def test_moved_time_rule(proof, scenario, monkeypatch):
    proof(scenario, monkeypatch)
