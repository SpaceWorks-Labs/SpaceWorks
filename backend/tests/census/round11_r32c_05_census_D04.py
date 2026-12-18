"""Round 32 lane C, shard 05 (decisions 627, 760, 1016): booking reminder eligibility.

``reminders._eligible``  a queued "starts" reminder still applies only while the booking starts STRICTLY after the dispatch instant. The confirmed booking comes from the booking
reminder world (``tests.bookings.bk_d_helpers.fixture``), is stamped to start at the New York scenario's next local midnight (``end``) and its 24 h step is scheduled through the
real ``schedule_reminders``: it is returned at ``end - 1us`` and refused at ``end`` and ``end + 1us`` (an elapsed rule on the booking's own start, not a tenant day).
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def eligible(invoke, case, patch):
    from apps.bookings.models import Booking
    from apps.bookings.reminder_delivery import SOURCE_KEY, identity
    from apps.makerspaces.models import Makerspace
    from apps.operations.reminder_services import schedule_reminders
    from tests.bookings.bk_d_helpers import fixture
    patch.setattr("apps.bookings.notifications.notify_booking_status", lambda *args, **kwargs: None)
    tenant, manager, sender, resource, grant, user, booking = fixture(patch, "r32c-" + uuid4().hex[:8])
    end = case.bounds[1]
    Makerspace.objects.filter(pk=tenant.pk).update(timezone="America/New_York", booking_reminder_lead_hours=[24])
    tenant.refresh_from_db()
    Booking.objects.filter(pk=booking.pk).update(starts_at=end, ends_at=end + HOUR)
    booking = Booking.objects.get(pk=booking.pk)
    assert booking.status == "confirmed", case.name
    schedule = schedule_reminders(makerspace=tenant, source=SOURCE_KEY, subject=identity(booking), kind="starts",
                                  due_at=booking.starts_at, offsets=(-86400,))[0]
    for at, present in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        found = invoke(tenant, schedule, at)
        assert (found is not None and found.pk == booking.pk) is present, (case.name, at, present)


_E = key("bookings.reminders", "_eligible")
CASES = {_E: callable_case(_E, eligible)}
DATABASE_CASES = set(CASES)
