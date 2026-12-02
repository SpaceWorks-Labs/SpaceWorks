"""Round 14: the staff machine resolvers that all end in `require_module(<space>, 'machines')`, run for a superadmin.

The outcome is `reach`: 'refused' only when the surface raises its own `module_disabled` for `machines`; anything the
helper raises afterwards (permission, absence) happened past the switch, whose read the cycle itself proves executed.
"""
from tests.census.r14_support_census_D13 import D, reach, reached_or_refused

ADMIN = 'apps/admin_api/'


def _seed(space):
    from tests.census.usage_world_census_D13 import machine
    machine(space)


def _machine(space):
    from apps.machines.models import Machine
    space.refresh_from_db()
    return Machine.objects.get(makerspace=space)


def _actor():
    from tests.census.usage_world_census_D13 import actor
    return actor()


def _resolved_machine(module):
    def call(space, key):
        import importlib
        helper = importlib.import_module('apps.admin_api.' + module)._resolved_machine
        return reach(lambda: helper(_actor(), _machine(space).pk), key)
    return call


def _machine_for(space, key):
    from apps.admin_api.views_machine_consumables import _machine_for
    return reach(lambda: _machine_for(_actor(), _machine(space).pk, lambda user, machine: True), key)


def _pricing_authorize(space, key):
    from apps.admin_api.views_machine_type_pricing import _authorize
    space.refresh_from_db()
    return reach(lambda: _authorize(_actor(), space.pk), key)


def _first_module_gate(space, key):
    from apps.admin_api.machine_access import _machines_module_first
    space.refresh_from_db()
    return reach(lambda: _machines_module_first(space.pk), key)


def _case(path, function, call):
    return D((ADMIN + path, function), ('machines',), call, reached_or_refused, seed=_seed)


CASES = {
    'machines_view_resolver': _case('views_machines.py', '_resolved_machine', _resolved_machine('views_machines')),
    'machines_actions_resolver': _case('views_machines_actions.py', '_resolved_machine',
                                       _resolved_machine('views_machines_actions')),
    'machine_operators_resolver': _case('views_machine_operators.py', '_resolved_machine',
                                        _resolved_machine('views_machine_operators')),
    'machine_documents_resolver': _case('views_machine_documents.py', '_resolved_machine',
                                        _resolved_machine('views_machine_documents')),
    'machine_consumables_resolver': _case('views_machine_consumables.py', '_machine_for', _machine_for),
    'machine_type_pricing_gate': _case('views_machine_type_pricing.py', '_authorize', _pricing_authorize),
    'machine_access_first_gate': _case('machine_access.py', '_machines_module_first', _first_module_gate),
}
