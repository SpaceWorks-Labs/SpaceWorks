"""Round 15 (decision 670, census D13 round 10): shared pieces of the gate-first reader cases.

Every reader here begins (or reaches, for the toggled key) a `require_module` / `require_feature` /
`require_capability` call whose refusal is the typed 404 `{"detail", "code": "module_disabled"|"feature_disabled",
"module"|"feature": key}`. The case runs the REAL reader (a function, a view method or a routed request through the
superadmin settings client) and reports 'refused' only when THAT typed refusal comes back for the toggled key. A
refusal for any other reason (permission, absent row, validation) is 'reached': it happened after the switch was read,
and `reader_cycle` itself proves the reader's own line and switch operand executed in every phase.
Django is imported lazily.
"""
from tests.census.r14_support_census_D13 import D, feat, fresh, reached_or_refused  # noqa: F401 - re-exported

__all__ = ('D', 'feat', 'fresh', 'reached_or_refused', 'gated', 'http_gated', 'actor', 'machine_row', 'seed_machine',
           'seed_inventory', 'seed_event', 'request_of', 'space_case')

CODES = ('module_disabled', 'feature_disabled', 'capability_disabled')


def _names(key):
    from apps.makerspaces.module_aliases import canonical_module_key
    names = {key, feat(key), canonical_module_key(feat(key))}
    if feat(key) == 'loans.enabled':
        # `module_enabled` answers False for every inventory-only module while this switch is off (platform.py), so
        # their typed module refusal IS this switch's refusal.
        from apps.makerspaces.loan_visibility import INVENTORY_ONLY_MODULES
        names |= set(INVENTORY_ONLY_MODULES)
    return names


def _refusal(detail, key):
    if not isinstance(detail, dict) or str(detail.get('code')) not in CODES:
        return False
    named = detail.get('module') or detail.get('feature')
    return named is None or str(named) in _names(key)


class CaseStop(Exception):
    """A case's own stop once the line under test has run."""


def expected_answer(exc):
    """Re-raise what no route answers with: a crash after the gate proves nothing about the switch."""
    from django.db import Error
    crashes = (ArithmeticError, AssertionError, AttributeError, ImportError, LookupError, NameError, RuntimeError,
               TypeError, ValueError, Error)
    domain = type(exc).__module__.startswith('apps.') and not isinstance(exc, RuntimeError)
    if isinstance(exc, crashes) and not domain:
        raise exc
    return exc


def gated(function, key):
    """'refused' when `function` raises the typed switch refusal for `key`; anything else means the switch was passed."""
    try:
        function()
    except Exception as exc:  # noqa: BLE001 - narrowed by expected_answer
        return 'refused' if _refusal(getattr(expected_answer(exc), 'detail', None), key) else 'reached'
    return 'reached'


def http_gated(space, key, method, route, args=(), data=None):
    from django.urls import reverse
    client = space._d13_settings_client
    header = {'HTTP_X_MAKERSPACE_ID': str(space.pk)}
    url = reverse(route, args=args)
    call = getattr(client, method)
    response = call(url, **header) if method == 'get' else call(url, {} if data is None else data, format='json',
                                                               **header)
    assert response.status_code < 500 and response.status_code not in (401, 405, 415), (route, response.status_code)
    return 'refused' if response.status_code == 404 and _refusal(getattr(response, 'data', None), key) else 'reached'


def actor():
    from tests.census.usage_world_census_D13 import actor as root
    return root()


def request_of():
    from types import SimpleNamespace
    return SimpleNamespace(user=actor(), data={}, query_params={})  # past the switch, views read both


def seed_machine(space):
    from tests.census.usage_world_census_D13 import machine
    machine(space)


def machine_row(space):
    from apps.machines.models import Machine
    return Machine.objects.get(makerspace=space)


def seed_inventory(space):
    from tests.census.r12_cases_census_D13 import seed_r12
    seed_r12(space, 'product_asset')


def seed_event(space):
    from tests.events.checkin_helpers import make_event
    make_event(space)


def space_case(path, function, keys, call, modules=(), features=(), seed=None):
    """A reader whose switch refusal is the whole contract: reached while on, typed refusal while off."""
    return D((path, function), tuple(keys), call, reached_or_refused, modules=tuple(modules), features=tuple(features),
             seed=seed)
