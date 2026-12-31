"""Time proofs of lot C functions that no longer read a clock themselves.

Their census keys are gone from the source inventory, so they are no longer registry cases. The behaviour they proved
through those functions is still worth holding, so each runs here on the same five dates.
"""
from importlib import import_module

import pytest

from tests.census.scenarios_census_D04 import SCENARIOS

_SHARDS = ("round8_defects", "round11_ad_06", "round11_mm_03", "round11_r9_03", "round11_r20_01", "round11_r22a_01",
           "round11_r22a_05", "round11_r22b_07", "round11_r32d_17")
_MODULES = [import_module(f"tests.census.{shard}_census_D04") for shard in _SHARDS]


def _params():
    for module in _MODULES:
        for operation, proof in module.MOVED_CASES.items():
            marks = [pytest.mark.django_db] if operation in module.MOVED_DATABASE else []
            if operation in getattr(module, "MOVED_TRANSACTIONAL", ()):
                marks = [pytest.mark.django_db(transaction=True)]
            for scenario in SCENARIOS:
                yield pytest.param(proof, scenario, marks=marks, id=f"{operation}-{scenario.name}")


@pytest.mark.parametrize("proof, scenario", _params())
def test_moved_lot_c_time_rule(proof, scenario, monkeypatch):
    proof(scenario, monkeypatch)
