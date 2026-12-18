"""Round 33 lane C, shard 18 (decisions 627, 760, 1016): the queued booking reminder is rechecked at delivery time.

The world is the booking reminder one of ``round11_r32c_05_census_D04`` (``tests.bookings.bk_d_helpers.fixture``, a confirmed booking stamped to start at the New York scenario's next local
midnight, its 24 h step scheduled by the real ``schedule_reminders``) plus the queued mail row the reminder dispatcher writes (an ``EmailLog`` for source ``bookings.booking`` carrying
``reminder_delivery.snapshot``).

* ``reminder_delivery.prepare``  a queued reminder is still rendered while the booking starts STRICTLY after the delivery instant: prepared at ``end - 1us``, refused at ``end`` and ``end + 1us``
  (an elapsed rule on the booking's own start, not a tenant day)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def prepare(invoke, case, patch):
    from apps.bookings.communication_recipients import recipient_account
    from apps.bookings.models import Booking
    from apps.bookings.reminder_delivery import SOURCE_KEY, identity, snapshot
    from apps.integrations.models import EmailLog
    from apps.makerspaces.models import Makerspace
    from apps.operations.reminder_services import schedule_reminders
    from tests.bookings.bk_d_helpers import fixture
    patch.setattr("apps.bookings.notifications.notify_booking_status", lambda *args, **kwargs: None)
    tenant, manager, sender, resource, grant, user, booking = fixture(patch, "r33c-" + uuid4().hex[:8])
    end = case.bounds[1]
    Makerspace.objects.filter(pk=tenant.pk).update(timezone="America/New_York", booking_reminder_lead_hours=[24])
    tenant.refresh_from_db()
    Booking.objects.filter(pk=booking.pk).update(starts_at=end, ends_at=end + HOUR)
    booking = Booking.objects.select_related("space__makerspace").get(pk=booking.pk)
    schedule = schedule_reminders(makerspace=tenant, source=SOURCE_KEY, subject=identity(booking), kind="starts", due_at=booking.starts_at, offsets=(-86400,))[0]
    account = recipient_account(tenant, booking.member_id, "reminder")
    assert account is not None, case.name
    for at, prepared in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        log = fill(EmailLog, {Makerspace: tenant}, makerspace=tenant, recipient_id=account.pk, to_email=account.email, feature="bookings", stream="bookings",
                   event="reminder", audience="requester", source_kind=SOURCE_KEY, source_id=booking.pk, source_metadata=snapshot(booking, schedule))
        freeze(patch, at)
        assert invoke(EmailLog.objects.get(pk=log.pk)) is prepared, (case.name, at, prepared)


_P = key("bookings.reminder_delivery", "prepare")
CASES = {_P: callable_case(_P, prepare)}
DATABASE_CASES = set(CASES)
