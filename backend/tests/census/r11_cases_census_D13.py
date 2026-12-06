"""Round 11 (group 2 remainder + registry/helper consumers): the REAL reader runs for the superadmin over a tenant
that holds the retained rows, on/off/restored through `reader_cycle`.

Same contract as `report_cases_census_D13`: `call(space, key)` is evaluated fresh each phase and `expect(key, on)` is
written from the reader's documented contract (a hidden source contributes nothing, a guard refuses), never from an
observation. Nothing here imports Django at module level.
"""
from types import SimpleNamespace

from tests.census.report_cases_census_D13 import OPS, RCase, _fresh

PREFIX = 'tests/census/test_connections_census_D13_r11_readers.py::'
APPS = 'apps/'
HARD, PRINT = 'hardware', 'printing'
INV_TOBUY, MACH_TOBUY = 'feature:inventory.tobuy', 'feature:machines.tobuy'
INV_WARR, MACH_WARR = 'feature:inventory.warranty', 'feature:machines.warranty'
LOANS = 'feature:loans.enabled'


def _actor():
    from tests.census.usage_world_census_D13 import actor
    return actor()


def _attempt(function):
    """'served' when the reader answers, 'refused' for its decided API refusal (never a swallowed crash)."""
    from django.http import Http404
    from rest_framework.exceptions import APIException
    try:
        function()
    except (APIException, Http404):
        return 'refused'
    return 'served'


def _served(key, on):
    return 'served' if on else 'refused'


def _truthy(key, on):
    return on


def _count(key, on):
    return 1 if on else 0


# --- dashboard counts: one tile per switch -------------------------------------------------------------------
def _tile(field):
    def call(space, key):
        from apps.operations.dashboard_counts import build_dashboard
        return build_dashboard(_fresh(space), actor=_actor())[field]
    return call


COUNTS = (OPS + 'dashboard_counts.py', 'build_dashboard')
OVERVIEW = {'machines': 'machines', 'events': 'events', 'bookings': 'bookings', 'membership': 'membership',
            LOANS: 'lending'}


def _overview(space, key):
    from apps.operations.platform_overview import build_platform_overview
    from apps.operations.platform_overview_window import resolve_window
    blocks = build_platform_overview(resolve_window('all_time'))['blocks']
    block = next((b for b in blocks if b['key'] == OVERVIEW[key]), None)
    return block is not None and any(r['makerspace_id'] == space.pk and r['values'] is not None
                                     for r in block['rows'])


def _warranties(space, key):
    from apps.operations.area_overview_care import warranties_tree
    return _attempt(lambda: warranties_tree(_actor(), _fresh(space)))


def _tobuy(space, key):
    from apps.operations.area_overview_upkeep import tobuy_tree
    return _attempt(lambda: tobuy_tree(_actor(), _fresh(space)))


def _consumables(space, key):
    from apps.operations.area_overview_upkeep import consumables_tree
    return _attempt(lambda: consumables_tree(_actor(), _fresh(space)))


def _shortages(space, key):
    from apps.operations.consumable_shortages import planned_shortages
    return _attempt(lambda: planned_shortages(_actor(), _fresh(space)))


def _recipient(space, key):
    from apps.accounts.models import User
    from apps.operations.reminder_members import recipient_member
    member = User.objects.get(username='d13-r11-member')
    found = recipient_member(_fresh(space), member.pk, 'hardware_requests')
    return found.username if found else None


def _recipient_expect(key, on):
    return 'd13-r11-member' if on else None


def _booking_arrival(space, key):
    from rest_framework.exceptions import NotFound
    from apps.bookings.models import Booking
    from apps.operations.related_facts import booking_facts
    booking = Booking.objects.get(space__makerspace=space)
    try:
        return booking_facts(_actor(), _fresh(space).pk, booking.pk).get('arrival') is not None
    except NotFound:
        return False


def _procurement(space, key):
    from apps.operations.reports_ab_procurement import build_procurement_performance
    return sorted({row['kind'] for row in build_procurement_performance(_fresh(space).pk, actor=_actor()).records})


def _procurement_expect(drops):
    def expect(key, on):
        return [HARD, PRINT] if on else [kind for kind in (HARD, PRINT) if kind != drops[key]]
    return expect


def _ledger(channel, field):
    def call(space, key):
        from apps.operations.reports_communications_ledgers import ledger_rows
        return sum(r[field] for r in ledger_rows(_fresh(space), 'day', None) if r['channel'] == channel)
    return call


def _tobuy_kinds(space, key):
    from apps.makerspaces.folded_capabilities import tobuy_kinds_on
    return sorted(tobuy_kinds_on(_fresh(space)))


def _kinds_expect(drops):
    def expect(key, on):
        return [HARD, PRINT] if on else [kind for kind in (HARD, PRINT) if kind != drops[key]]
    return expect


WIDGET_FOR = {'bookings': 'community.bookings', 'presence': 'community.checkins', 'events': 'events.upcoming',
              'machines': 'machines.hours_all_time', 'machine_service': 'printing.queue'}


def _stat_source(space, key):
    from apps.makerspaces.public_stats_catalogue import source_available
    return bool(source_available(_fresh(space), WIDGET_FOR[key]))


def _website(module):
    def call(space, key):
        from apps.makerspaces.website_visibility import website_enabled
        return bool(website_enabled(SimpleNamespace(makerspace=_fresh(space)), module))
    return call


def _deployment_any(space, key):
    from apps.makerspaces.deployment_modules import any_makerspace_enables
    _fresh(space)
    return bool(any_makerspace_enables(key))


def _stats_on(space, key):
    from apps.inventory.public_stats_community import _on
    return bool(_on(_fresh(space), key))


def _linked_on(space, key):
    from apps.events.linked_change_notices import _on
    return bool(_on(_fresh(space), key))


def _adapters(space, key):
    from apps.devices.adapter_access import adapters_enabled
    return bool(adapters_enabled(_fresh(space).pk))


def _integrations(space, key):
    from apps.devices.integration_access import integrations_enabled
    return bool(integrations_enabled(_fresh(space).pk))


def _require_integrations(space, key):
    # 1290 sweep (1471, c1641419e): the staff surface now raises the module/feature refusal itself
    from django.http import Http404
    from rest_framework.exceptions import APIException
    from apps.devices.integration_access import require_integrations
    try:
        require_integrations(_fresh(space).pk)
    except (APIException, Http404):
        return False
    return True


def _overview_case(path, keys, modules=(), features=()):
    return RCase(((OPS + path, ''),), keys, modules, (), _overview, _truthy, features)


def _tile_case(key, field, seeds, modules=(), features=()):
    return RCase((COUNTS,), (key,), modules, seeds, _tile(field), _count, features)


WARR = ('machines.warranty', 'inventory.warranty')
TOBUY = ('machines.tobuy', 'inventory.tobuy')
DEVICES = ('devices', 'machines', 'machine_service')
CASES = {
    'counts_loans': _tile_case(LOANS, 'overdue_loans', ('loan_overdue',), (), ('loans.enabled',)),
    'counts_service': _tile_case('machine_service', 'prints_awaiting_collection', ('service',), ('machine_service',)),
    'counts_email': _tile_case('email', 'failed_emails', ('failed_email',), ('email',)),
    'counts_asset_warranty': _tile_case(INV_WARR, 'warranty_expiring', ('asset_warranty',), (), ('inventory.warranty',)),
    'counts_machine_warranty': _tile_case(MACH_WARR, 'warranty_expiring', ('machine_warranty',), ('machines',),
                                          ('machines.warranty',)),
    'counts_maintenance': _tile_case('feature:machines.maintenance', 'maintenance_overdue', ('maintenance_overdue',),
                                     ('machines',), ('machines.maintenance',)),
    'overview_activity': _overview_case('platform_overview_activity.py', ('machines', 'events', 'bookings',
                                                                         'membership'),
                                        ('machines', 'events', 'bookings', 'membership')),
    'overview_lending': _overview_case('platform_overview_people.py', (LOANS,), (), ('loans.enabled',)),
    'warranties_machines': RCase(((OPS + 'area_overview_care.py', 'warranties_tree'),), (MACH_WARR,), ('machines',),
                                 ('off:inventory.warranty',), _warranties, _served, WARR),
    'warranties_inventory': RCase(((OPS + 'area_overview_care.py', 'warranties_tree'),), (INV_WARR,), ('machines',),
                                  ('off:machines.warranty',), _warranties, _served, WARR),
    'tobuy_machines': RCase(((OPS + 'area_overview_upkeep.py', 'tobuy_tree'),), (MACH_TOBUY,), ('machines',),
                            ('off:inventory.tobuy',), _tobuy, _served, TOBUY),
    'tobuy_inventory': RCase(((OPS + 'area_overview_upkeep.py', 'tobuy_tree'),), (INV_TOBUY,), ('machines',),
                             ('off:machines.tobuy',), _tobuy, _served, TOBUY),
    'consumables_tree': RCase(((OPS + 'area_overview_upkeep.py', 'consumables_tree'),),
                              ('staff_admin', 'feature:inventory.consumables'), ('staff_admin',), (), _consumables,
                              _served, ('inventory.consumables',)),
    'planned_shortages': RCase(((OPS + 'consumable_shortages.py', 'planned_shortages'),),
                               ('feature:inventory.consumables',), (), (), _shortages, _served,
                               ('inventory.consumables',)),
    'recipient_member': RCase(((OPS + 'reminder_members.py', 'recipient_member'),), ('membership',), ('membership',),
                              ('member_with_email',), _recipient, _recipient_expect),
    'booking_facts_arrival': RCase(((OPS + 'related_facts.py', 'booking_facts'),), ('feature:bookings.checkin',),
                                   ('bookings',), ('booking',), _booking_arrival, _truthy, ('bookings.checkin',)),
    'procurement': RCase(((OPS + 'reports_ab_procurement.py', 'build_procurement_performance'),),
                         (INV_TOBUY, MACH_TOBUY, 'machine_service'), ('machine_service', 'machines'), ('tobuy',),
                         _procurement, _procurement_expect({INV_TOBUY: HARD, MACH_TOBUY: PRINT,
                                                            'machine_service': PRINT}), TOBUY),
    'ledger_email': RCase(((OPS + 'reports_communications_ledgers.py', 'ledger_rows'),), ('email',), ('email',),
                          ('email_log',), _ledger('email', 'delivery_count'), _count),
    'ledger_inbox': RCase(((OPS + 'reports_communications_ledgers.py', 'ledger_rows'),), ('notifications',),
                          ('notifications',), ('inbox_row',), _ledger('in_app', 'inbox_created_count'), _count),
    'tobuy_kinds': RCase(((APPS + 'makerspaces/folded_capabilities.py', 'tobuy_kinds_on'),), (INV_TOBUY, MACH_TOBUY),
                         ('machines',), (), _tobuy_kinds, _kinds_expect({INV_TOBUY: HARD, MACH_TOBUY: PRINT}), TOBUY),
    'stat_source': RCase(((APPS + 'makerspaces/public_stats_catalogue.py', 'source_available'),),
                         ('bookings', 'presence', 'events', 'machines', 'machine_service'),
                         ('bookings', 'presence', 'events', 'machines', 'machine_service'), (), _stat_source,
                         _truthy),
    'website_bookings': RCase(((APPS + 'makerspaces/website_visibility.py', 'website_enabled'),),
                              ('bookings', 'feature:bookings.website'), ('bookings',), (), _website('bookings'),
                              _truthy, ('bookings.website',)),
    'website_events': RCase(((APPS + 'makerspaces/website_visibility.py', 'website_enabled'),),
                            ('events', 'feature:events.website'), ('events',), (), _website('events'), _truthy,
                            ('events.website',)),
    'deployment_any': RCase(((APPS + 'makerspaces/deployment_modules.py', 'any_makerspace_enables'),),
                            ('member_accounts', 'mobile'), ('member_accounts', 'mobile'), (), _deployment_any,
                            _truthy),
    'stats_community': RCase(((APPS + 'inventory/public_stats_community.py', '_on'),),
                             ('bookings', 'membership', 'presence'), ('bookings', 'membership', 'presence'), (),
                             _stats_on, _truthy),
    'linked_notices': RCase(((APPS + 'events/linked_change_notices.py', '_on'),), ('bookings', 'request_workflow'),
                            ('events', 'bookings'), (), _linked_on, _truthy),
    'adapter_access': RCase(((APPS + 'devices/adapter_access.py', 'adapters_enabled'),), ('machines', 'machine_service'),
                            DEVICES, (), _adapters, _truthy, ('machines.integrations',)),
    'integration_require': RCase(((APPS + 'devices/integration_access.py', 'require_integrations'),),
                                 ('machines', 'machine_service'), DEVICES, (), _require_integrations, _truthy,
                                 ('machines.integrations',)),
    'integration_access': RCase(((APPS + 'devices/integration_access.py', 'integrations_enabled'),),
                                ('machines', 'machine_service'), DEVICES, (), _integrations, _truthy,
                                ('machines.integrations',)),
}


def case_keys():
    return tuple((name, key) for name, case in CASES.items() for key in case.keys)


def r11_proofs():
    node = PREFIX + 'test_reader_reads_its_switch_both_ways'
    return {(*reader, key): node for case in CASES.values() for reader in case.readers for key in case.keys}
