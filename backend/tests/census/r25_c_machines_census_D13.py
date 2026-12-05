"""Round 23 (lane C, `r25c`): machines, procurement, inventory, warranty and device readers.

Core `staff_admin` readers (move to inventory, linked use x2, warranty enforce / locked host / asset view) were removed in
round 25 (lane e): a core module has no off phase, so running the line is not a behaviour proof; they are reviewed N/A rows in
`r25_na_e_census_D13.py`. Non-core switches are observed through the behaviour they change. Django is imported
lazily.
"""
from tests.census.r25_c_support_census_D13 import (
    APPS, D, actor, fresh, gated, http_gated, made_hardware_tobuy, made_machine, made_printing_tobuy, member_row, ns,
    queried, ran, reached_or_refused, request_of, space_case, surface, truthy, value_case,
)


def _induction(space, key):
    from apps.machines.induction import require_induction
    return gated(lambda: require_induction(fresh(space)), key)


def _supervised_open(space, key):
    from tests.census.r15_support_census_D13 import machine_row
    return http_gated(space, key, 'post', 'member-supervised-session-open', (machine_row(space).pk,), {'event_id': 1})


def _stock_eligible(space, key):
    from apps.machines.notifications_p2_stock import eligible, version
    from apps.procurement.models import ToBuyItem
    item = ToBuyItem.objects.get(pk=space._d13_r25c_tobuy.pk)
    envelope = ns(makerspace_id=space.pk, source_id=item.pk, revision=version(item), audience='staff', event='requested',
                  recipient_id=None, makerspace=fresh(space))
    return bool(eligible(envelope))


def seed_schedule(space):
    from datetime import date, timedelta
    from apps.maintenance.models import MaintenanceSchedule
    made_machine(space)
    space._d13_r25c_schedule = MaintenanceSchedule.objects.create(
        machine=space._d13_r25c_machine[1], description='r25c', interval_days=30, next_due=date.today() + timedelta(days=30))


def _maintenance_eligible(space, key):
    from apps.machines.notifications_p2_maintenance import eligible, version
    from apps.maintenance.models import MaintenanceSchedule
    row = MaintenanceSchedule.objects.select_related('machine__machine_type').get(pk=space._d13_r25c_schedule.pk)
    envelope = ns(makerspace_id=space.pk, source_id=row.pk, revision=version(row), audience='staff', event='created',
                  recipient_id=None, makerspace=fresh(space), context={'schedule': True})
    return bool(eligible(envelope))


def _presence_machines(space, key):
    from django.utils import timezone
    from apps.machines.models import MachineSession
    from apps.presence.related import _machines
    now = timezone.now()
    return queried(lambda: _machines(actor(), fresh(space), ns(account_id=0, started_at=now), now), MachineSession._meta.db_table)


def _move(view_name, core=False):
    def call(space, key):
        from apps.procurement import views_move
        view = getattr(views_move, view_name)()
        view.request = ns(user=actor(), data={})
        run = lambda: view.post(view.request, space._d13_r25c_tobuy.pk)  # noqa: E731
        return ran(run) if core else gated(run, key)
    return call


def _mark_bought(space, key):
    from apps.payments.models import LedgerEntry
    from apps.procurement.views_vendors import ToBuyMarkBoughtView
    view = ToBuyMarkBoughtView()
    data = {'amount': '1.000', 'method': LedgerEntry.Method.values[0], 'vendor_id': 1}
    view.request = ns(user=actor(), data=data)
    return gated(lambda: view.post(view.request, space._d13_r25c_tobuy.pk), key)


def _next_events(space, key):
    from apps.inventory.public_offers import next_events
    return bool(next_events([fresh(space)]))


def seed_event(space):
    from tests.census.r17_support_census_D13 import made_event
    made_event(space)


def _device_entry(key):
    from apps.devices.route_registry import DEVICE_ROUTES
    for (name, method), entry in sorted(DEVICE_ROUTES.items()):
        if key in entry.modules and entry.auth_mode == 'device_signature':
            return name, method, entry
    raise AssertionError(('no device route requiring', key))


def _device_permission(space, key):
    from apps.devices.permissions import DeviceRoutePermission
    from apps.devices.principal import DevicePrincipal
    from uuid import uuid4
    name, method, entry = _device_entry(key)
    principal = DevicePrincipal(uuid4(), space.pk, sorted(entry.kinds)[0], 1, 'r25c')
    request = ns(resolver_match=ns(view_name=name), method=method, user=principal)
    from apps.makerspaces.guards import SurfaceOff
    try:
        return 'reached' if DeviceRoutePermission().has_permission(request, None) else 'refused'
    except SurfaceOff as exc:
        return 'refused' if exc.key == key else 'reached'


DEVICE_MODULES = ('devices', 'machines', 'machine_service', 'qr_print_batches')
STOCK = APPS + 'machines/notifications_p2_stock.py'
STAFF_ADMIN = ('staff_admin',)
TOBUY = ('inventory.tobuy',)

CASES = {
    'r25c_induction': space_case(APPS + 'machines/induction.py', 'require_induction', ('events',), _induction,
                                 modules=('machines',)),
    'r25c_stock_hardware': value_case(STOCK, 'eligible', ('feature:inventory.tobuy',), _stock_eligible,
                                      seed=made_hardware_tobuy),
    'r25c_stock_printing': value_case(STOCK, 'eligible', ('feature:machines.tobuy',), _stock_eligible,
                                      modules=('machines',), seed=made_printing_tobuy),
    'r25c_maintenance_eligible': value_case(APPS + 'machines/notifications_p2_maintenance.py', 'eligible',
                                            ('feature:machines.maintenance',), _maintenance_eligible, modules=('machines',),
                                            seed=seed_schedule),
    'r25c_presence_machines': space_case(APPS + 'presence/related.py', '_machines', ('machines',), _presence_machines,
                                         modules=('machines', 'presence'), features=('machines.sessions',)),
    'r25c_move_refill': space_case(APPS + 'procurement/views_move.py', 'ToBuyRefillConsumableView.post', ('machines',),
                                   _move('ToBuyRefillConsumableView'), features=TOBUY, seed=made_hardware_tobuy),
    'r25c_move_printing': space_case(APPS + 'procurement/views_move.py', 'ToBuyMoveToPrintingView.post', ('machine_service',),
                                     _move('ToBuyMoveToPrintingView'), modules=('machines', 'machine_service'),
                                     features=TOBUY, seed=made_hardware_tobuy),
    'r25c_mark_bought': space_case(APPS + 'procurement/views_vendors.py', 'ToBuyMarkBoughtView.post',
                                   ('feature:inventory.vendors',), _mark_bought, features=TOBUY, seed=made_hardware_tobuy),
    'r25c_next_events': value_case(APPS + 'inventory/public_offers.py', 'next_events', ('events',), _next_events,
                                   seed=seed_event),
    'r25c_device_permission': space_case(APPS + 'devices/permissions.py', 'DeviceRoutePermission.has_permission',
                                         ('machines', 'machine_service', 'qr_print_batches'), _device_permission,
                                         modules=DEVICE_MODULES),
}
