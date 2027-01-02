"""Round 15: machine, booking-link and adapter readers whose first act is the module / capability refusal."""
from tests.census.r15_support_census_D13 import (
    actor, fresh, gated, http_gated, machine_row, request_of, seed_event, seed_machine, space_case,
)

ADMIN = 'apps/admin_api/'
MACHINES = ('machines',)


def _http(method, route, args=lambda space: (), data=None):
    def call(space, key):
        return http_gated(space, key, method, route, args(space), data)
    return call


def _pk(space):
    return (space.pk,)


def seed_outsider(space):
    """Staff here who may not see machines: the list's other switch line answers only such a caller."""
    from tests.census.r17_support_census_D13 import made_staff
    made_staff(space, 'inventory_manager')


def _types_list(space, key):
    """Both callers: the list reads its switch before refusing staff without machines, and for everyone else."""
    from django.urls import reverse
    from tests.census.r15_support_census_D13 import _refusal
    from tests.return_helpers import authenticated_client
    response = authenticated_client(space._d13_staff).get(reverse('admin-machine-types', args=[space.pk]))
    closed = response.status_code == 404 and _refusal(response.data, key)
    assert closed or response.status_code == 403, response.status_code  # never a list
    root = http_gated(space, key, 'get', 'admin-machine-types', (space.pk,))
    assert (root == 'refused') == closed, (root, response.status_code)
    return root


def _machine_pk(space):
    return (machine_row(space).pk,)


def _machine_access_space(space, key):
    from apps.admin_api.views_machine_access import _space
    return gated(lambda: _space(actor(), space.pk), key)


def _image_machine(space, key):
    from apps.admin_api.views_machine_image import MachineImageView
    return gated(lambda: MachineImageView()._machine(request_of(), machine_row(space).pk), key)


def _downtime_machine(space, key):
    from apps.admin_api.views_machine_downtime import _machine
    return gated(lambda: _machine(request_of(), machine_row(space).pk), key)


def _service_visible(space, key):
    from apps.admin_api.views_machine_service_common import _visible_makerspace
    return gated(lambda: _visible_makerspace(actor(), space.pk), key)


def _printer_space(space, key):
    from apps.admin_api.views_machine_service_printer import _space
    return gated(lambda: _space(actor(), space.pk), key)


def _type_policy(space, key):
    from apps.admin_api.views_machine_type_policy import MachineTypePolicyView
    return gated(lambda: MachineTypePolicyView().resolve(actor(), space.pk, 1), key)


def _booking_machine_type(space, key):
    from apps.bookings.services_spaces import _machine_type
    return gated(lambda: _machine_type(fresh(space), 1), key)


def _booking_machine(space, key):
    from apps.bookings.services_spaces import _machine
    return gated(lambda: _machine(fresh(space), 1), key)


def _machine_use_event(space, key):
    from apps.events.views_machine_use import AdminMachineUseEventView
    return gated(lambda: AdminMachineUseEventView()._resolve(request_of(), space.pk, 'machine', 1), key)


def _workshop_event(space, key):
    from apps.events.models import Event
    from apps.events.machine_link_access import authorized_workshop_event
    event = Event.objects.get(makerspace=space)
    return gated(lambda: authorized_workshop_event(actor(), fresh(space), event.pk), key)


def _printer_adapter(space, key):
    from apps.devices.printer_access import require_adapter
    return gated(lambda: require_adapter(space.pk), key)


def _label_adapter(space, key):
    from apps.devices.label_access import require_adapter
    return gated(lambda: require_adapter(space.pk), key)


def _open_access(space, key):
    return http_gated(space, key, 'patch', 'admin-machine-open-access', _machine_pk(space),
                      {'open_to_all_members': True})


def _create_machine_type(space, key):
    """The route reads the module twice: before validating, and again under the space lock. Each must refuse alone."""
    from unittest import mock
    call = _http('post', 'admin-machine-types', _pk,
                 {'name': 'D13 type', 'slug': 'd13-type',
                  'capability_config': {'metering_unit': 'minutes', 'requires_booking': False}})
    first = call(space, key)
    with mock.patch('apps.admin_api.views_machine_types.require_module', side_effect=lambda *args: None):
        locked = call(space, key)
    return first if first == locked else 'the two reads disagree'


CASES = {
    'machines_list': space_case(ADMIN + 'views_machines.py', 'MachineListCreateView.get', MACHINES,
                                _http('get', 'admin-machines', _pk)),
    'machine_types_list': space_case(ADMIN + 'views_machine_types.py', 'MachineTypeListCreateView.get', MACHINES,
                                     _types_list, seed=seed_outsider),
    'machine_types_create': space_case(ADMIN + 'views_machine_types.py', 'MachineTypeListCreateView.post', MACHINES,
                                       _create_machine_type),
    'machine_type_patch': space_case(ADMIN + 'views_machine_types.py', 'MachineTypeDetailView.patch', MACHINES,
                                     _http('patch', 'admin-machine-type-detail', lambda s: (s.pk, 1))),
    'operator_candidates': space_case(ADMIN + 'views_machine_candidates.py', 'MachineOperatorCandidatesView.get',
                                      MACHINES, _http('get', 'admin-machine-operator-candidates', _machine_pk),
                                      seed=seed_machine),
    'usage_candidates': space_case(ADMIN + 'views_machine_usage_candidates.py', 'MachineUsageCandidatesView.get',
                                   MACHINES, _http('get', 'admin-machine-usage-candidates', _machine_pk),
                                   seed=seed_machine),
    # 1290 sweep: reads moved into _require_machine_bookings; still gate machines, bookings and machines.time_booking at backend/apps/admin_api/views_machine_bookings.py:27
    'machine_bookings': space_case(ADMIN + 'views_machine_bookings.py', '_require_machine_bookings',
                                   ('machines', 'bookings', 'feature:machines.time_booking'),
                                   _http('get', 'admin-machine-bookings', _pk), modules=('machines', 'bookings'),
                                   features=('machines.time_booking',)),
    'machine_open_access': space_case(ADMIN + 'views_machine_access.py', 'MachineOpenAccessView.patch', MACHINES,
                                      _open_access, seed=seed_machine),
    'machine_access_space': space_case(ADMIN + 'views_machine_access.py', '_space', MACHINES, _machine_access_space),
    'machine_image': space_case(ADMIN + 'views_machine_image.py', 'MachineImageView._machine', MACHINES,
                                _image_machine, seed=seed_machine),
    'machine_downtime': space_case(ADMIN + 'views_machine_downtime.py', '_machine', ('feature:machines.maintenance',),
                                   _downtime_machine, modules=MACHINES, features=('machines.maintenance',),
                                   seed=seed_machine),
    'service_visible_space': space_case(ADMIN + 'views_machine_service_common.py', '_visible_makerspace',
                                        ('machine_service',), _service_visible, modules=('machines',)),
    'service_printer_space': space_case(ADMIN + 'views_machine_service_printer.py', '_space', ('machine_service',),
                                        _printer_space, modules=('machines',)),
    'type_policy': space_case(ADMIN + 'views_machine_type_policy.py', 'MachineTypePolicyView.resolve', MACHINES,
                              _type_policy),
    'booking_machine_type': space_case('apps/bookings/services_spaces.py', '_machine_type', MACHINES,
                                       _booking_machine_type),
    'booking_machine': space_case('apps/bookings/services_spaces.py', '_machine', ('feature:machines.time_booking',),
                                  _booking_machine, modules=('machines', 'bookings'),
                                  features=('machines.time_booking',)),
    'booking_type_list': space_case('apps/bookings/views_admin_machine_types.py', 'BookingMachineTypeListView.get',
                                    MACHINES, _http('get', 'admin-booking-machine-types', _pk), modules=('bookings',)),
    'machine_use_options': space_case('apps/events/views_machine_use.py', 'AdminMachineUseOptionsView.get', MACHINES,
                                      _http('get', 'admin-machine-use-event-options', _pk), modules=('events',)),
    'machine_use_event': space_case('apps/events/views_machine_use.py', 'AdminMachineUseEventView._resolve', MACHINES,
                                    _machine_use_event, modules=('events',)),
    'service_report': space_case('apps/machines/service_reports_views.py', 'MakerspaceMachineServiceReportView.get',
                                 ('reports',), _http('get', 'admin-makerspace-machine-service-report', _pk),
                                 modules=('machines', 'machine_service')),
    'workshop_event': space_case('apps/events/machine_link_access.py', 'authorized_workshop_event', MACHINES,
                                 _workshop_event, modules=('events', 'bookings'), seed=seed_event),
    'printer_adapter': space_case('apps/devices/printer_access.py', 'require_adapter',
                                  ('machine_service', 'machines'), _printer_adapter,
                                  modules=('devices', 'machines', 'machine_service')),
    'label_adapter': space_case('apps/devices/label_access.py', 'require_adapter', ('qr_print_batches',),
                                _label_adapter, modules=('devices', 'qr_print_batches')),
}
