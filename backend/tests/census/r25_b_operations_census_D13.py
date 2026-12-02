"""Round 22, lane B (`r25b`): `apps/operations` readers (the requests-hub sources, reports, the showcase command).

Same contract as rounds 15-21 (the REAL reader runs on / off / restored). A hub `Source` declares `available(actor, space)`:
the case calls it for the superadmin and reports whether the source is offered. Django is imported lazily.
"""
from tests.census.r18_support_census_D13 import (
    APPS, actor, fresh, gated, made_event, member_row, ns, request_of, seed_member, space_case, value_case,
)

OPS = APPS + 'operations/'
HUB = OPS + 'requests_hub/'
MEMBERSHIP = ('membership',)


def _offered(getter):
    def call(space, key):
        return tuple(bool(source.available(actor(), fresh(space))) for source in getter())
    return call


def _events_sources():
    from apps.operations.requests_hub import sources_events
    return sources_events.EVENT_REGISTRATION, sources_events.EVENT_COLLABORATION


def _programme_sources():
    from apps.operations.requests_hub import sources_programme
    return sources_programme.EVENT_APPLICATION, sources_programme.ROLE_APPLICATION


def _shop_sources():
    from apps.operations.requests_hub import sources_money
    return (sources_money.SHOP_ORDER,)


def _booking_sources():
    from apps.operations.requests_hub import sources_work
    return (sources_work.BOOKING,)


def _people_sources():
    from apps.operations.requests_hub import sources_people
    return (sources_people.MEMBERSHIP_APPLICATION, sources_people.INVITATION_REQUEST, sources_people.ERASURE_REQUEST,
            sources_people.VOLUNTEER_HOURS)


def _people_expect(key, on):
    if key == 'membership':
        return (on,) * 4
    if key == 'feature:membership.erasure':
        return (True, True, on, True)
    return (True, True, True, on)


def _consumable_sources(space, key):
    from apps.events.models import EventConsumablePlanContext, EventLoanContext
    from apps.operations.reports_consumable_context import _sources
    return _sources(actor(), fresh(space), EventConsumablePlanContext.objects.all(), EventLoanContext.objects.all()
                    )[1].query.is_empty()


def seed_machine_type(space):
    from apps.machines.models import MachineType
    space._d13_r25b_type = MachineType.objects.create(makerspace=space, name='d13 r25b', slug='d13-r25b')
    space._d13_r25b_count = 0


def _showcase_machine(space, key):
    from apps.operations.management.commands import _showcase_machines as showcase
    space._d13_r25b_count += 1
    return gated(lambda: showcase._machine(fresh(space), actor(), space._d13_r25b_type,
                                           'd13 r25b %s' % space._d13_r25b_count, 'Bench', {}), key)


def _technician(space, key):
    from apps.operations.reports_machine_maintenance_v2 import _technician_spaces
    return gated(lambda: _technician_spaces(space.pk, space._d13_staff), key)


def seed_technician(space):
    from tests.census.r18_support_census_D13 import made_staff
    made_staff(space, 'technician')


def _shortage_view(space, key):
    from apps.operations.views_consumable_shortages import PlannedShortageListView
    return gated(lambda: PlannedShortageListView().get(request_of(), space.pk), key)


CASES = {
    'r25b_hub_events': value_case(HUB + 'sources_events.py', '', ('events',), _offered(_events_sources),
                                  lambda key, on: (on, on)),
    'r25b_hub_programme': value_case(HUB + 'sources_programme.py', '', ('events',), _offered(_programme_sources),
                                     lambda key, on: (on, on), features=('events.hackathons',)),
    'r25b_hub_shop': value_case(HUB + 'sources_money.py', '', ('shop',), _offered(_shop_sources), lambda key, on: (on,)),
    'r25b_hub_bookings': value_case(HUB + 'sources_work.py', '', ('bookings',), _offered(_booking_sources),
                                    lambda key, on: (on,)),
    'r25b_hub_people': value_case(HUB + 'sources_people.py', '',
                                  ('membership', 'feature:membership.erasure', 'feature:membership.volunteer_credit'),
                                  _offered(_people_sources), _people_expect, modules=MEMBERSHIP,
                                  features=('membership.erasure', 'membership.volunteer_credit')),
    'r25b_consumable_sources': value_case(OPS + 'reports_consumable_context.py', '_sources', ('request_workflow',),
                                          _consumable_sources, lambda key, on: not on, modules=('events',),
                                          features=('inventory.consumables',)),
    'r25b_showcase_machine': space_case(OPS + 'management/commands/_showcase_machines.py', '_machine', ('machines',),
                                        _showcase_machine, seed=seed_machine_type),
    'r25b_technician_spaces': space_case(OPS + 'reports_machine_maintenance_v2.py', '_technician_spaces', ('machines',),
                                         _technician, features=('machines.maintenance',), seed=seed_technician),
    'r25b_shortage_view': space_case(OPS + 'views_consumable_shortages.py', 'PlannedShortageListView.get',
                                     ('staff_admin',), _shortage_view, features=('inventory.consumables',)),
}
