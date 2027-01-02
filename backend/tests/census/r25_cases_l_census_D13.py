"""The names a consumable plan's source shows: an event title and a booked room, each behind its own module.

ON both names are told; with one module off that name is left out and the other stays; restored both are back, so the
plan context rows survived. Registered through `r14_cases_census_D13.lane_modules()`. The two public-offer cases moved here from
`r25_cases_k_census_D13.py` to keep that shard at 300 lines or fewer. Django is imported lazily.
"""
from tests.census.r14_support_census_D13 import truthy
from tests.census.r18_support_census_D13 import APPS, D, actor, fresh, made_staff

HR = APPS + 'hardware_requests/'
NAMES = {'events': 'd13 vinyl night', 'bookings': 'd13 print room'}


def seed_plans(space):
    from datetime import timedelta
    from django.utils import timezone
    from apps.bookings.models import BookableSpace, Booking, BookingConsumablePlanContext
    from apps.events.models import Event, EventConsumablePlanContext
    from apps.inventory.equipment_kit_services import create_template
    from apps.inventory.models_equipment_proposals import EquipmentConsumablePlan
    from tests.return_helpers import make_product
    made_staff(space)
    vinyl = make_product(space, 'd13 vinyl', is_consumable=True)
    _, version = create_template(actor=space._d13_staff, makerspace_id=space.pk, name='d13 vinyl kit',
                                 lines=[{'product_id': vinyl.pk, 'kind': 'consumable', 'quantity_per_person': 2}])

    def plan():
        return EquipmentConsumablePlan.objects.create(makerspace=space, borrower=space._d13_staff,
                                                      kit_version=version, lines=version.lines)
    starts = timezone.now() + timedelta(days=2)
    event = Event.objects.create(makerspace=space, title=NAMES['events'], starts_at=starts,
                                 ends_at=starts + timedelta(hours=2))
    room = BookableSpace.objects.create(makerspace=space, name=NAMES['bookings'])
    booking = Booking.objects.create(space=room, name='Asha', email='asha@example.test', starts_at=starts,
                                     ends_at=starts + timedelta(hours=1))
    space._d13_plans = [plan(), plan()]
    EventConsumablePlanContext.objects.create(makerspace=space, plan=space._d13_plans[0], event=event)
    BookingConsumablePlanContext.objects.create(makerspace=space, plan=space._d13_plans[1], booking=booking)


def _subjects(space, key):
    from apps.separability.equipment_context_bridge import plan_subjects
    found = plan_subjects(actor(), fresh(space), [plan.pk for plan in space._d13_plans])
    return sorted(name for name, _ in found.values())


def seed_public_catalogue(space):
    from apps.makerspaces.models import Makerspace
    Makerspace.objects.filter(pk=space.pk).update(public_site_enabled=True, public_inventory_enabled=True)


def _lends_in_public(space, key):
    from unittest import mock
    from apps.hardware_requests.public_lending import lends_in_public
    if key != 'feature:loans.enabled':
        return lends_in_public(fresh(space))
    # With lending off both modules already answer off, so the feature read on the next line is never reached through
    # them. They are held on here, so that the feature check has to refuse on its own.
    with mock.patch('apps.makerspaces.platform.module_enabled', side_effect=lambda makerspace, module_key: True):
        return lends_in_public(fresh(space))


def _gives_in_public(space, key):
    from apps.payments.donations.views_member import gives_in_public
    return gives_in_public(fresh(space))


CASES = {
    'r25l_plan_subjects': D(
        (APPS + 'separability/equipment_context_bridge.py', 'plan_subjects'), ('events', 'bookings'), _subjects,
        lambda key, on: sorted(name for module, name in NAMES.items() if on or module != key),
        modules=('events', 'bookings', 'public_inventory'), features=('inventory.consumables',), seed=seed_plans),
    'r25k_public_lending': D((HR + 'public_lending.py', 'lends_in_public'), ('public_inventory', 'feature:loans.enabled'),
                             _lends_in_public, truthy, modules=('public_inventory', 'request_workflow'),
                             features=('loans.enabled',), seed=seed_public_catalogue),
    'r25k_public_giving': D((APPS + 'payments/donations/views_member.py', 'gives_in_public'),
                            ('feature:finance.donations',), _gives_in_public, truthy, features=('finance.donations',),
                            seed=seed_public_catalogue),
}
