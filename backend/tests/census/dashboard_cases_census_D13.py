"""Dashboard queues that read one switch per source (round 10, group 2 remainder).

Same contract as `report_cases_census_D13`: the REAL builder runs for the superadmin over a tenant holding the
retained rows, on/off/restored. A hidden source drops its own queue item / count and nothing else.
"""
from tests.census.report_cases_census_D13 import CASES as REPORT_CASES, OPS, RCase, _fresh, proofs_for, seed_row

ATTENTION = OPS + 'dashboard_attention.py'


def _items(function, markers):
    def call(space, key):
        from django.utils import timezone
        from apps.operations import dashboard_attention
        from tests.census.usage_world_census_D13 import actor
        rows = getattr(dashboard_attention, function)(actor(), _fresh(space), timezone.now())
        return markers[key] in {row['key'] for row in rows}
    return call


def _handover(space, key):
    from apps.operations.dashboard_handover import handover_home
    from tests.census.usage_world_census_D13 import actor
    queues = handover_home(actor(), _fresh(space))
    return queues['pickups'] if key in ('machines', 'machine_service') else queues['overdue']


def _programme(space, key):
    from apps.operations.dashboard_programmes import programme_counts
    from tests.census.usage_world_census_D13 import actor
    failed = []
    counts = programme_counts(_fresh(space), events=key == 'events', bookings=key == 'bookings',
                              actor=actor(), failed_areas=failed)
    return bool(counts), failed


def _outages(space, key):
    from apps.operations.dashboard_programmes import _room_outages_week
    from tests.census.usage_world_census_D13 import actor
    return _room_outages_week(_fresh(space), actor())


def _schedule(space, key):
    from datetime import timedelta
    from django.utils import timezone
    from apps.operations.schedule import _maintenance
    from tests.census.usage_world_census_D13 import actor
    now = timezone.now()
    return len(_maintenance(actor(), _fresh(space), now - timedelta(days=1), now + timedelta(days=2)))


def _truthy(key, on):
    return on


def _one(key, on):
    return 1 if on else 0


def _handover_expect(key, on):
    return 1 if on else 0


def _programme_expect(key, on):
    return (on, [])


def seed_any(space, key, seed):
    if seed == 'loan_overdue':
        from datetime import timedelta
        from django.utils import timezone
        from apps.hardware_requests.models import HardwareRequest
        from tests.census.usage_world_census_D13 import actor
        from tests.return_helpers import make_issued_request, make_product
        issued = make_issued_request(space, actor(), [(make_product(space, 'Overdue item'), 1)])
        HardwareRequest.objects.filter(pk=issued.pk).update(return_due_at=timezone.now() - timedelta(days=1))
    elif seed == 'service':
        from tests.census.usage_world_census_D13 import seed
        seed(space, 'machine_service')
    elif seed == 'maintenance_schedule':
        from datetime import date
        from apps.maintenance.models import MaintenanceSchedule
        from tests.census.usage_world_census_D13 import machine
        MaintenanceSchedule.objects.create(machine=machine(space)[1], description='d13', interval_days=30,
                                           next_due=date.today())
    elif seed == 'room_outage':
        from apps.bookings.models import BookableSpace
        from apps.maintenance.models import RoomOutage
        room = BookableSpace.objects.create(makerspace=space, name='d13 room')
        RoomOutage.objects.create(makerspace=space, room=room, mode='block', reason='d13')
    else:
        seed_row(space, key, seed)


def _attention(function, markers, modules=(), features=()):
    return RCase(((ATTENTION, function),), tuple(markers), modules, (), _items(function, markers), _truthy,
                 features)


DASH_CASES = {
    'attention_lending': _attention('lending', {'feature:loans.enabled': 'pending_requests'}, (),
                                    ('loans.enabled',)),
    'attention_machines': _attention(
        'machines', {'machines': 'machines_down', 'machine_service': 'jobs_to_review',
                     'feature:machines.maintenance': 'maintenance_overdue'},
        ('machines', 'machine_service'), ('machines.maintenance',)),
    'attention_events': _attention('events', {'events': 'events_today'}, ('events',)),
    'attention_bookings': _attention(
        'bookings', {'bookings': 'pending_bookings', 'feature:bookings.room_maintenance': 'room_outages_week'},
        ('bookings',), ('bookings.room_maintenance',)),
    'attention_shop': _attention('shop', {'shop': 'shop_to_prepare'}, ('shop',)),
    'attention_people': _attention(
        'people', {'feature:membership.guest_passes': 'guest_passes_today',
                   'feature:membership.volunteer_credit': 'volunteer_hours_pending'},
        ('membership',), ('membership.guest_passes', 'membership.volunteer_credit')),
    'handover_home': RCase(((OPS + 'dashboard_handover.py', 'handover_home'),),
                           ('feature:loans.enabled', 'request_workflow', 'machines', 'machine_service'),
                           ('machines', 'machine_service'), ('loan_overdue', 'service'), _handover,
                           _handover_expect, ('loans.enabled',)),
    'programme_counts': RCase(((OPS + 'dashboard_programmes.py', 'programme_counts'),), ('events', 'bookings'),
                              ('events', 'bookings'), (), _programme, _programme_expect),
    'room_outages': RCase(((OPS + 'dashboard_programmes.py', '_room_outages_week'),),
                          ('feature:bookings.room_maintenance',), ('bookings',), ('room_outage',), _outages, _one,
                          ('bookings.room_maintenance',)),
    'schedule_machines': RCase(((OPS + 'schedule.py', '_maintenance'),), ('feature:machines.maintenance',),
                               ('machines',), ('maintenance_schedule',), _schedule, _one, ('machines.maintenance',)),
    'schedule_rooms': RCase(((OPS + 'schedule.py', '_maintenance'),), ('feature:bookings.room_maintenance',),
                            ('bookings',), ('room_outage',), _schedule, _one, ('bookings.room_maintenance',)),
}
ALL_CASES = {**REPORT_CASES, **DASH_CASES}


def all_case_keys():
    return tuple((name, key) for name, case in ALL_CASES.items() for key in case.keys)


def dashboard_proofs():
    return proofs_for(DASH_CASES)
