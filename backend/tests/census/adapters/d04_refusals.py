"""Point adapter that also accepts refusal witnesses whose error carries a stable code.

Programme and guest-pass errors keep their machine code in ``detail["code"]`` / ``error_code``
rather than DRF's per-field codes, so the shared Probe comparison cannot read them. A Refusal
names the error class and reads the code through a reviewed accessor; success probes are
ordinary d04_points.Probe values.
"""
from contextlib import closing
from dataclasses import dataclass, field

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_points import Probe, assert_probe


def detail_code(error):
    return error.detail["code"]


@dataclass(frozen=True)
class Refusal:
    values: dict = field(default_factory=dict)
    error: type = Exception
    code: str = ""
    read: object = detail_code


def mixed_adapter(operation, witnesses):
    def exercise(invoke, scenario, patch):
        count = 0
        with closing(witnesses(scenario, patch)) as probes:
            for probe in probes:
                count += 1
                if isinstance(probe, Refusal):
                    with pytest.raises(probe.error) as caught:
                        invoke(**probe.values)
                    assert probe.read(caught.value) == probe.code, operation
                else:
                    assert_probe(invoke, probe, operation)
        assert count > 0, (operation, "empty witness matrix")
    return callable_case(operation, exercise)


__all__ = ["Probe", "Refusal", "mixed_adapter"]
