"""Round 33 lane C, shard 11 (decisions 627, 760, 1016): the member payment list by LOCAL due day and the event room hold window.

* ``payments.views_member.MemberPaymentHistoryView.get``  the member's own list reports a pending charge ``due_today`` through its local due day and ``overdue`` from the next local midnight
  (the ``due_state`` filter agrees); the charge is raised by the real ``services.create_payment`` and its due instant stamped to the local midnight
* ``bookings.event_holds.tentative_booking_ids``  a pending event-linked booking holds the room for a range iff its window, padded by ``buffer_before + buffer_after`` minutes, STRICTLY overlaps it:
  ``booking.starts_at < range_end + pad`` and ``booking.ends_at > range_start - pad``

The room hold uses the arrival world of ``round11_r32c_01`` (New York tenant, instant room) with the events module on and a real ``EventBookingDecision`` link.
"""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r32c_01_census_D04 import HOUR, arrival_world
from tests.census.round11_r33c_09_census_D04 import subject_request
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def payment_history(invoke, case, patch):
    from django.urls import reverse
    from apps.payments.services import create_payment
    from tests.bookings.staff_grant_helpers import client_for
    world = mk_world(case)
    start, end = case.bounds
    request = subject_request(world)
    payment = create_payment(makerspace=world.space, subject_type="membership_request", subject_id=request.pk, member=request.user,
                             amount=Decimal("10"), currency="usd", created_by=world.actor, due_at=start)  # due the scenario's local day D, at its local midnight
    client = client_for(request.user)
    url = reverse("member-payment-history", kwargs={"makerspace_id": world.space.pk})
    for at, state in ((start + 12 * HOUR, "due_today"), (end - EDGE, "due_today"), (end, "overdue"), (end + EDGE, "overdue")):
        freeze(patch, at)
        for asked in ("", "overdue", "due_today"):
            response = client.get(url, {"due_state": asked} if asked else {})
            assert response.status_code == 200, (case.name, at, asked, response.status_code, getattr(response, "data", None))
            rows = {row["id"]: row for row in response.data}
            listed = True if not asked else state == asked
            assert (payment.pk in rows) is listed, (case.name, at, asked, sorted(rows))
            if payment.pk in rows:
                assert rows[payment.pk]["due_state"] == state, (case.name, at, rows[payment.pk]["due_state"])


def tentative(invoke, case, patch):
    from apps.bookings.models import BookableSpace, Booking
    from apps.events.models import Event
    from apps.events.models_booking_decision import EventBookingDecision
    from apps.makerspaces.models import Makerspace
    end = case.bounds[1]
    w = arrival_world(patch, end, away=True)
    Makerspace.objects.filter(pk=w.tenant.pk).update(enabled_modules=sorted(set(w.tenant.enabled_modules or []) | {"events"}))
    before, after = 10, 20
    BookableSpace.objects.filter(pk=w.resource.pk).update(buffer_before_minutes=before, buffer_after_minutes=after)
    resource = BookableSpace.objects.select_related("makerspace").get(pk=w.resource.pk)
    pad = timedelta(minutes=before + after)
    pending = Booking.objects.create(space=resource, member=w.owner, name="Ada", email="ada@example.test", phone="1", starts_at=end, ends_at=end + HOUR,
                                     status="pending")
    event = Event.objects.create(makerspace=resource.makerspace, title="Bootcamp", starts_at=end, ends_at=end + HOUR, is_public=True, status="published")
    EventBookingDecision.objects.create(makerspace=resource.makerspace, event=event, booking=pending, operation_id=uuid4(), intent={})
    first, last = pending.starts_at, pending.ends_at
    probes = (((last + pad, last + pad + HOUR), False, "range starts at the padded end"), ((last + pad - EDGE, last + pad + HOUR), True, "one microsecond inside"),
              ((first - HOUR, first - pad), False, "range ends at the padded start"), ((first - HOUR, first - pad + EDGE), True, "one microsecond inside"))
    for (start_at, end_at), held, label in probes:
        assert (pending.pk in invoke(resource, start_at, end_at)) is held, (case.name, label)


_K = (("payments.views_member", "MemberPaymentHistoryView.get", payment_history), ("bookings.event_holds", "tentative_booking_ids", tentative))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset({key("payments.views_member", "MemberPaymentHistoryView.get")})  # an HTTP read: autocommit, no held gate lock
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
