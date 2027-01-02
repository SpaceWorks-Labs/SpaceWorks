"""The staff member 360 (`admin_api/member_activity*`): each area reads its switch on, off and restored.

The member holds one row per area. ON: the block counts that row and lists it for a viewer who manages the area. OFF:
the area (or its part) is absent, never a zero. Restored: the same rows are counted again, so nothing was lost.
Registered through `r14_cases_census_D13.lane_modules()`. Django is imported lazily.
"""
from tests.census.r18_support_census_D13 import APPS, D, actor, fresh, member_row, seed_member

FILE = APPS + 'admin_api/member_activity.py'
PROFILE = APPS + 'admin_api/member_activity_membership.py'


def _member(space):
    seed_member(space)
    return space._d13_member.user


def _window():
    from datetime import timedelta
    from django.utils import timezone
    now = timezone.now()
    return now + timedelta(days=1), now + timedelta(days=1, hours=1)


def seed_booking(space):
    from apps.bookings.models import BookableSpace, Booking
    member = _member(space)
    room = BookableSpace.objects.create(makerspace=space, name='d13 activity room')
    start, end = _window()
    Booking.objects.create(space=room, member=member, name='Asha', email='asha@example.test',
                           starts_at=start, ends_at=end)


def seed_registration(space):
    from tests.events.checkin_helpers import make_event, register
    register(make_event(space), _member(space))


def seed_order(space):
    from apps.shop.models import ShopOrder
    ShopOrder.objects.create(makerspace=space, buyer=_member(space), pickup_code='D13ACT1', currency='INR',
                             status='paid')


def seed_machine_use(space):
    from django.utils import timezone
    from apps.machines.models import MachineServiceRequest, MachineSession, ServiceBucket
    from tests.census.usage_world_census_D13 import machine
    member = _member(space)
    kind, row = machine(space)
    bucket = ServiceBucket.objects.create(machine=row, name='d13 activity')
    MachineServiceRequest.objects.create(makerspace=space, bucket=bucket, requester=member, member=member,
                                         assigned_machine=row, title='d13 activity job')
    # Finished: a space cannot turn sessions or machines off while one is still running.
    MachineSession.objects.create(makerspace=space, machine=row, machine_type=row.machine_type, member=member,
                                  source='staff', started_at=timezone.now(), ended_at=timezone.now())


def seed_people(space):
    from datetime import date, timedelta
    from django.utils import timezone
    from apps.machines.models import MachineAccessGrant
    from apps.makerspaces.models import GuestPass, VolunteerHourEntry
    from tests.census.usage_world_census_D13 import machine
    member = _member(space)
    now = timezone.now()
    GuestPass.objects.create(makerspace=space, holder=member, kind='day', status='active', valid_from=now,
                             valid_until=now + timedelta(hours=4), pass_date=date.today())
    VolunteerHourEntry.objects.create(makerspace=space, member=member, minutes=30, worked_on=date.today())
    MachineAccessGrant.objects.create(makerspace=space, member=member, machine=machine(space)[1], granted_at=now)


def seed_grouping(space):
    from apps.groupings.models import GroupingDimension, GroupingValue, MembershipGroupingValue
    _member(space)
    dimension = GroupingDimension.objects.create(makerspace=space, name='Chapter', slug='d13-chapter')
    value = GroupingValue.objects.create(makerspace=space, dimension=dimension, name='North', slug='north')
    MembershipGroupingValue.objects.create(makerspace=space, membership=member_row(space), dimension=dimension,
                                           value=value)


def _area(name):
    def call(space, key):
        from apps.admin_api import member_activity
        block = getattr(member_activity, name)(actor(), fresh(space), space._d13_member.user)
        return None if block is None else (block['count'], len(block['rows'] or []))
    return call


def _one_row(key, on):
    return (1, 1) if on else None


def _machines_expect(key, on):
    if on:
        return (2, 2)
    # The machines module hides the whole area; jobs and sessions each hide only their own rows.
    return None if key == 'machines' else (1, 1)


PEOPLE = {'guest_passes': 'feature:membership.guest_passes',
          'volunteer_entries': 'feature:membership.volunteer_credit', 'machine_access': 'machines'}


def _people(space, key):
    from apps.admin_api.member_activity import people
    block = people(actor(), fresh(space), space._d13_member.user)
    return {name: block[name] for name in PEOPLE if name in block}


def _people_expect(key, on):
    return {name: 1 for name, switch in PEOPLE.items() if on or switch != key}


def _profile(space, key):
    from apps.admin_api.member_activity_membership import membership_profile
    block = membership_profile(actor(), fresh(space), space._d13_member.user)
    return None if block is None else block.get('groupings', 'absent')


def _profile_expect(key, on):
    if on:
        return 1
    return None if key == 'membership' else 'absent'


CASES = {
    'r25i_bookings': D((FILE, 'bookings'), ('bookings',), _area('bookings'), _one_row, seed=seed_booking),
    'r25i_events': D((FILE, 'events'), ('events',), _area('events'), _one_row, seed=seed_registration),
    'r25i_shop': D((FILE, 'shop'), ('shop',), _area('shop'), _one_row, seed=seed_order),
    'r25i_machines': D((FILE, 'machines'), ('machines', 'machine_service', 'feature:machines.sessions'),
                       _area('machines'), _machines_expect, modules=('machines', 'machine_service'),
                       features=('machines.sessions',), seed=seed_machine_use),
    'r25i_people': D((FILE, 'people'), tuple(PEOPLE.values()), _people, _people_expect,
                     modules=('membership', 'machines'),
                     features=('membership.guest_passes', 'membership.volunteer_credit'), seed=seed_people),
    'r25i_profile': D((PROFILE, 'membership_profile'), ('membership', 'feature:membership.groupings'), _profile,
                      _profile_expect, modules=('membership',), features=('membership.groupings',),
                      seed=seed_grouping),
}
