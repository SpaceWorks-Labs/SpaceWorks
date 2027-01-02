"""Round 14 (decision 670): shared pieces of the direct-reader family.

Each case runs the REAL reader function, on/off/restored through `reader_cycle`, for a tenant built by `world`.
`call(space, key)` is evaluated fresh each phase (the space is refreshed first so a stale cached row never answers);
`expect(key, on)` is written from the reader's documented contract, never from an observation. Django is imported lazily.
"""
from dataclasses import dataclass
from typing import Callable, Optional

PREFIX = 'tests/census/test_connections_census_D13_r14_readers.py::'
CYCLE = PREFIX + 'test_direct_reader_reads_its_switch_both_ways'


@dataclass(frozen=True)
class D:
    reader: tuple
    keys: tuple
    call: Callable
    expect: Callable
    modules: tuple = ()
    features: tuple = ()
    seed: Optional[Callable] = None


def fresh(space):
    space.refresh_from_db()
    return space


def feat(key):
    return key.removeprefix('feature:')


def raised(function):
    """('ok',) when the reader answers, else ('raised', ExceptionName): the reader's own refusal type is the result."""
    try:
        function()
    except Exception as exc:  # noqa: BLE001 - the refusal type is exactly what the case asserts
        return ('raised', type(exc).__name__)
    return ('ok',)


def refusal(function):
    """('ok',) or ('refused',): a typed API refusal or a 404, whichever class the surface raises."""
    from django.http import Http404
    from rest_framework.exceptions import APIException
    try:
        function()
    except (APIException, Http404):
        return ('refused',)
    return ('ok',)


def reach(function, key):
    """'refused' only when the surface answers its own `module_disabled` for THIS key, else 'reached'."""
    from tests.census.r15_support_census_D13 import expected_answer
    from apps.makerspaces.guards import SurfaceOff
    try:
        function()
    except SurfaceOff as exc:
        return 'refused' if exc.key == feat(key) else 'reached'
    except Exception as exc:  # noqa: BLE001 - any other refusal happens AFTER the switch was read
        expected_answer(exc)
        return 'reached'
    return 'reached'


def truthy(key, on):
    return on


def none_or_zero(key, on):
    return 0 if on else None


def ok_or(name):
    return lambda key, on: ('ok',) if on else ('raised', name)


def ok_or_refused(key, on):
    return ('ok',) if on else ('refused',)


def reached_or_refused(key, on):
    return 'reached' if on else 'refused'
