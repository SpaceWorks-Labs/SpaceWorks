"""Round 16 (decision 670, census D13 round 11): shared pieces of the value / gate reader cases.

Same contract as round 15: the REAL reader runs for a `world` tenant on / off / restored through `reader_cycle`, and the
case reports what the reader answers. Two families:

* gate readers raise the typed switch refusal (`gated`, `gated_any`, `http_status`, `invalid`): 'refused' only for that
  refusal, 'reached' for anything the reader does after its switch was read;
* value readers answer a different VALUE with the switch on and off (`value_case`): the expectation is written from the
  reader's own contract (a projection present / absent, a section listed / omitted), never from an observation.

Django is imported lazily.
"""
from types import SimpleNamespace

from tests.census.r15_support_census_D13 import (  # noqa: F401 - re-exported
    CODES, D, actor, expected_answer, feat, fresh, gated, http_gated, request_of, seed_event, space_case,
)
from tests.census.r14_support_census_D13 import reached_or_refused, truthy  # noqa: F401


def gated_any(function):
    """'refused' for any typed switch refusal, whichever module / feature it names (a module key governing a feature)."""
    try:
        function()
    except Exception as exc:  # noqa: BLE001 - what happens after the gate is not this case's concern
        detail = getattr(expected_answer(exc), 'detail', None)
        return 'refused' if isinstance(detail, dict) and str(detail.get('code')) in CODES else 'reached'
    return 'reached'


def invalid(function):
    """'refused' when the reader answers its own DRF ValidationError (a switch-guarded value), else 'reached'."""
    from rest_framework.exceptions import ValidationError
    try:
        function()
    except ValidationError:
        return 'refused'
    except Exception as exc:  # noqa: BLE001 - raised after the switch was read
        expected_answer(exc)
        return 'reached'
    return 'reached'


def empty_list(function):
    """'refused' when the reader short-circuits to [] without touching anything else; any failure means it went on."""
    try:
        result = function()
    except Exception as exc:  # noqa: BLE001 - the on-phase body ran against a stand-in row and failed past the switch
        expected_answer(exc)
        return 'reached'
    return 'refused' if result == [] else 'reached'


def http_status(space, method, route, args=(), data=None):
    """The status code of a routed request through the superadmin settings client."""
    from django.urls import reverse
    client = space._d13_settings_client
    header = {'HTTP_X_MAKERSPACE_ID': str(space.pk)}
    call = getattr(client, method)
    url = reverse(route, args=args)
    response = call(url, **header) if method == 'get' else call(url, {} if data is None else data, format='json',
                                                               **header)
    assert response.status_code < 500, (route, response.status_code)
    return response


def not_found(space, method, route, args=()):
    """'refused' when the surface answers a plain 404 (a switch with no typed body), else 'reached'."""
    return 'refused' if http_status(space, method, route, args).status_code == 404 else 'reached'


def stand_in(space, **values):
    """A plain namespace shaped like the row a reader reads its makerspace from."""
    return SimpleNamespace(makerspace=fresh(space), makerspace_id=space.pk, **values)


def value_case(path, function, keys, call, expect=truthy, modules=(), features=(), seed=None):
    """A reader that answers a different value when its switch is off; `expect(key, on)` is its contract."""
    return D((path, function), tuple(keys), call, expect, modules=tuple(modules), features=tuple(features), seed=seed)


def on_only(key, on):
    return on


def off_only(key, on):
    return not on
