"""Round 26, lane f (`r25f`): the `apps/events` and `apps/payments` readers lane b left blocked.

Same contract as rounds 15-22: the REAL reader runs on / off / restored. Worlds are built per case and per phase where a
phase would otherwise hit a replay early return (one booking / link per phase). Django is imported lazily.

* `r25f_link_revalidate`: `link_machine_booking.revalidate` line 57. `write_boundary` runs the closure first (before the
  body), so with `machines.time_booking` off the closure refuses; line 81 and the declared dependency are reviewed N/A
  (`r25_na_f_census_D13`) because this closure always answers first.
* `r25f_replace_link`: `replace_machine_link` line 151, a plain service: a workshop event, a link to a cancelled machine
  booking (one per phase) and a second machine resource.
* `r25f_feed_token`: the combined calendar feed served through a real bearer token.
* `r25f_linked_finance`: the booking room charge section exists only for an event that holds a booking decision.
"""
from tests.census.r18_support_census_D13 import (
    APPS, actor, event_row, fresh, gated, made_event, made_staff, ns, seed_member, space_case, value_case,
)

EV = APPS + 'events/'
FEATURE = 'feature:machines.time_booking'


def r25_f_machine_world(space, *, linked=False):
    """Staff, a booker, a draft workshop event, two machine-time resources and three bookings (one per phase)."""
    from datetime import timedelta
    from django.utils import timezone
    from apps.bookings.models import BookableSpace, Booking
    from apps.events.models import Event
    from apps.events.models_machine_booking_link import EventMachineBookingLink
    from apps.machines.models import Machine, MachineType
    made_staff(space)
    seed_member(space)
    booker = space._d13_member.user
    start = timezone.now() + timedelta(days=2)
    space._d13_event = Event.objects.create(makerspace=space, title='d13 r26 workshop', starts_at=start,
                                            ends_at=start + timedelta(hours=2), status=Event.Status.DRAFT)
    times = []
    for name in ('laser', 'cnc'):
        kind = MachineType.objects.create(makerspace=space, slug='d13-r26-' + name, name=name)
        machine = Machine.objects.create(makerspace=space, machine_type=kind, name=name + ' A')
        times.append(BookableSpace.objects.create(
            makerspace=space, name=name + ' A time', kind=BookableSpace.Kind.MACHINE, machine=machine,
            machine_type=kind, approval_mode=BookableSpace.ApprovalMode.INSTANT))
    space._d13_r26_times, space._d13_r26_calls, space._d13_r26_pairs = times, 0, []
    for index in range(3):
        begin = start + timedelta(hours=3 * index)
        booking = Booking.objects.create(
            space=times[0], member=booker, name='d13 r26', email=booker.email or 'd13-r26@example.test', starts_at=begin,
            ends_at=begin + timedelta(hours=1), status='cancelled' if linked else 'confirmed')
        link = (EventMachineBookingLink.objects.create(makerspace=space, event=space._d13_event, booking=booking)
                if linked else None)
        space._d13_r26_pairs.append((link, booking))


def r25_f_replace_world(space):
    r25_f_machine_world(space, linked=True)


def _link_revalidate(space, key):
    from apps.events.machine_booking_links import link_machine_booking
    booking = space._d13_r26_pairs[0][1]
    return gated(lambda: link_machine_booking(space._d13_staff, fresh(space), space._d13_event.pk,
                                              booking_id=booking.pk), key)


def _replace_link(space, key):
    from apps.events.machine_booking_links import replace_machine_link
    link, booking = space._d13_r26_pairs[space._d13_r26_calls]
    space._d13_r26_calls += 1
    return gated(lambda: replace_machine_link(
        space._d13_staff, fresh(space), space._d13_event.pk, link.pk, expected_booking_id=booking.pk,
        space_id=space._d13_r26_times[1].pk, member_id=space._d13_member.user.pk, starts_at=booking.starts_at,
        ends_at=booking.ends_at, price_confirmation='d13-r26'), key)


def r25_f_feed_seed(space):
    from django.db import transaction
    from apps.events.calendar_feed_tokens import issue_or_rotate
    seed_member(space)
    with transaction.atomic():
        space._d13_r26_token = issue_or_rotate(space, space._d13_member.user, 'combined')[1]


def _feed_token(space, key):
    from django.urls import reverse
    from rest_framework.test import APIClient
    url = reverse('public-combined-calendar-feed', kwargs={'makerspace_slug': space.slug,
                                                           'raw_token': space._d13_r26_token})
    return 'refused' if APIClient().get(url).status_code == 404 else 'reached'


def r25_f_finance_seed(space):
    from uuid import uuid4
    from apps.events.models_booking_decision import EventBookingDecision
    made_event(space)
    EventBookingDecision.objects.create(makerspace=space, event=space._d13_event, creator=None, operation_id=uuid4(),
                                        intent={'version': 1})


def _linked_finance(space, key):
    from apps.payments.event_linked_finance import linked_finance
    return 'booking_room_charge' in linked_finance(ns(user=actor()), fresh(space), event_row(space))


SHADOW_PAIRS = ()

CASES = {
    'r25f_link_revalidate': space_case(
        EV + 'machine_booking_links.py', 'link_machine_booking.revalidate', (FEATURE,), _link_revalidate,
        modules=('events', 'bookings', 'machines'), seed=r25_f_machine_world),
    'r25f_replace_link': space_case(
        EV + 'machine_booking_links.py', 'replace_machine_link', (FEATURE,), _replace_link,
        modules=('events', 'bookings', 'machines'), seed=r25_f_replace_world),
    'r25f_feed_token': space_case(
        EV + 'views_calendar_feeds_r2.py', '_TokenFeedView.get', ('feature:calendar.combined_feed',), _feed_token,
        modules=('events',), features=('calendar.combined_feed',), seed=r25_f_feed_seed),
    'r25f_linked_finance': value_case(
        APPS + 'payments/event_linked_finance.py', 'linked_finance', ('bookings',), _linked_finance,
        modules=('events', 'bookings'), seed=r25_f_finance_seed),
}
