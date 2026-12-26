"""The names a consumable plan's source shows: an event title and a booked room, each behind its own module.

ON both names are told; with one module off that name is left out and the other stays; restored both are back, so the
plan context rows survived. Registered through `r14_cases_census_D13.lane_modules()`. Django is imported lazily.
"""
from tests.census.r18_support_census_D13 import APPS, D, actor, fresh, made_staff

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


CASES = {
    'r25l_plan_subjects': D(
        (APPS + 'separability/equipment_context_bridge.py', 'plan_subjects'), ('events', 'bookings'), _subjects,
        lambda key, on: sorted(name for module, name in NAMES.items() if on or module != key),
        modules=('events', 'bookings', 'public_inventory'), features=('inventory.consumables',), seed=seed_plans),
}
