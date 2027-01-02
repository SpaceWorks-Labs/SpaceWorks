"""Single-space report/dashboard helpers that read one switch each (round 9, group 2).

Every case runs the REAL helper for a tenant that holds a retained row, on/off/restored through `reader_cycle`.
`call(space, key)` is evaluated fresh each phase; `expect(key, on)` is written from the helper's documented
contract (a hidden source yields nothing), never from an observation.
"""
from dataclasses import dataclass
from typing import Callable

PREFIX = 'tests/census/test_connections_census_D13_r9_readers.py::'
LAYER = {'bookings': 'bookings', 'events': 'events', 'machines': 'machine_jobs'}


@dataclass(frozen=True)
class Case:
    reader: tuple
    keys: tuple
    modules: tuple
    features: tuple
    seed: str
    call: Callable
    expect: Callable


def _fresh(space):
    space.refresh_from_db()
    return space


def _scope(space):
    from apps.machines import role_scope
    from tests.census.usage_world_census_D13 import actor
    return role_scope.manage_scope_for(actor(), space.pk)


def _shop(space, key):
    from apps.operations.reports_shop_consumable_costs import shop_visible
    return shop_visible(_fresh(space), None)


def _machine_available(space, key):
    from apps.machines.models import Machine
    from apps.operations.related_facts_sections import machine_available
    from tests.census.usage_world_census_D13 import actor
    _fresh(space)
    return machine_available(actor(), Machine.objects.select_related('makerspace').get(makerspace=space))


def _layers(space, key):
    from apps.operations.schedule import available_layers
    from tests.census.usage_world_census_D13 import actor
    return LAYER[key] in available_layers(actor(), _fresh(space))


def _context(space, key):
    from apps.operations.reports_loan_context import _context_visible
    from tests.census.usage_world_census_D13 import actor
    return _context_visible(actor(), _fresh(space))


def _booking_facts(space, key):
    from apps.operations.reports_machine_facts import booking_facts
    return bool(list(booking_facts(_fresh(space), _scope(space))))


def _service_facts(space, key):
    from apps.operations.reports_machine_facts import service_facts
    return bool(list(service_facts(_fresh(space), _scope(space))))


def _consumable_sources(space, key):
    from apps.operations.reports_platform_consumables import _sources
    from tests.census.usage_world_census_D13 import actor
    return _sources(_fresh(space), actor())[0].count()


def _mobile_devices(space, key):
    from apps.operations.reports_mobile_devices import build_mobile_devices
    return len(build_mobile_devices(_fresh(space).pk).records) > 0


def _reminder_source(space, key):
    from types import SimpleNamespace
    from apps.operations.reminder_sweeper import _source_enabled
    return _source_enabled(_fresh(space), SimpleNamespace(module='staff_admin', requires_notifications=True, feature=''))


def _inventory_assets(space, key):
    from apps.operations.reports_inventory import _assets
    _fresh(space)
    return (_assets(None).count(), _assets(space.pk).count())


def _pair(key, on):
    return (1, 1) if on else (0, 0)


def _truthy(key, on):
    return on


def _count(key, on):
    return 1 if on else 0


OPS = 'apps/operations/'
CASES = {
    'shop_visible': Case((OPS + 'reports_shop_consumable_costs.py', 'shop_visible'), ('shop',), ('shop',), (), '',
                         _shop, _truthy),
    'machine_available': Case((OPS + 'related_facts_sections.py', 'machine_available'),
                              ('machines', 'feature:machines.sessions'), ('machines',), ('machines.sessions',),
                              'machine', _machine_available, _truthy),
    'available_layers': Case((OPS + 'schedule.py', 'available_layers'), ('bookings', 'events', 'machines'),
                             ('bookings', 'events', 'machines'), (), '', _layers, _truthy),
    'context_visible': Case((OPS + 'reports_loan_context.py', '_context_visible'), ('events', 'bookings'),
                            ('events', 'bookings'), (), '', _context, _truthy),
    'booking_facts': Case((OPS + 'reports_machine_facts.py', 'booking_facts'), ('bookings',),
                          ('bookings', 'machines'), (), 'machines', _booking_facts, _truthy),
    'service_facts': Case((OPS + 'reports_machine_facts.py', 'service_facts'), ('machine_service',),
                          ('machine_service',), (), 'machine_service', _service_facts, _truthy),
    'platform_consumable_sources': Case((OPS + 'reports_platform_consumables.py', '_sources'), ('machine_service',),
                                        ('machine_service',), (), 'machine_service', _consumable_sources, _count),
    'reminder_source': Case((OPS + 'reminder_sweeper.py', '_source_enabled'), ('notifications',), ('notifications',),
                            (), '', _reminder_source, _truthy),
    'inventory_assets': Case((OPS + 'reports_inventory.py', '_assets'), ('asset_units',), ('asset_units', 'reports'), (), 'asset',
                             _inventory_assets, _pair),
    'mobile_devices': Case((OPS + 'reports_mobile_devices.py', 'build_mobile_devices'), ('mobile',), ('mobile',), (),
                           'mobile', _mobile_devices, _truthy),
}


def case_keys():
    return tuple((name, key) for name, case in CASES.items() for key in case.keys)


def simple_proofs():
    return {(*case.reader, key): PREFIX + 'test_helper_reads_its_switch_both_ways'
            for case in CASES.values() for key in case.keys}
