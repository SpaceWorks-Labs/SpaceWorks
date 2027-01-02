"""Shared exact probes for scalar time contracts, with independent witnesses.

The real signature supplies invocation, never expected values. Witnesses supply
literal results/refusals; HTTP status and DRF codes are compared together.
No argument is required: an injected-clock operation can have a bodyless call.
"""
from contextlib import closing
from dataclasses import dataclass, field

import pytest

from tests.census.adapters.d04_callables import callable_case


@dataclass(frozen=True)
class Probe:
    values: dict = field(default_factory=dict)
    expected: object = None
    error: type | None = None
    status: int | None = None
    codes: object = None
    attributes: dict = field(default_factory=dict)


def assert_probe(invoke, probe, operation):
    if probe.error is None:
        result = invoke(**probe.values)
        assert result == probe.expected, operation
        for name, expected in probe.attributes.items():
            assert getattr(result, name) == expected, (operation, name)
        return
    with pytest.raises(probe.error) as caught:
        invoke(**probe.values)
    error = caught.value
    # Plain Python errors have neither HTTP status nor DRF codes.
    if isinstance(getattr(error, "code", None), str):
        codes = error.code  # Typed services may retain raw detail strings.
    else:
        codes = error.get_codes() if hasattr(error, "get_codes") else None
    assert (getattr(error, "status_code", None), codes) == (probe.status, probe.codes), operation
    for name, expected in probe.attributes.items():
        assert getattr(error, name) == expected, (operation, name)


def point_adapter(operation, witnesses):
    def exercise(invoke, scenario, patch):
        count = 0
        # Always unwind timezone/settings contexts held by a witness generator,
        # including when a product regression interrupts it at a yielded probe.
        with closing(witnesses(scenario, patch)) as probes:
            for probe in probes:
                count += 1
                assert_probe(invoke, probe, operation)
        assert count > 0, (operation, "empty witness matrix")
    return callable_case(operation, exercise)
