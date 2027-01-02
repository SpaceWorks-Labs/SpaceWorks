"""Round 11 round-8 shard 04 (decision 832): booking history split at ``now`` from ONE table.

Contracts (``liveness``: the stored instant sits at the scenario day's END in New York; clock ``end - 1us``, ``end``,
``end + 1us``):

* ``member_activity_service._bookings``  ``upcoming`` while ``ends_at >= now`` (``live_gte``), ``past`` once
  ``ends_at < now`` (``due_lt``): one booking is in exactly one of the two lists at every clock
* ``profile_activity_p2.bookings``  a milestone is counted once its moment has been reached: an ``arrived_at`` <= now of a
  confirmed booking, or the ``ends_at`` <= now of a COMPLETED one (``due_lte``); a future moment, and the arrival of a pending booking, is never counted
"""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from tests.census.round11_r8_world_census_D04 import ZERO, liveness
from tests.census.scenarios_census_D04 import key


def _booking(tenant, value, *, side=None, **shape):
    from apps.bookings.models import BookableSpace, Booking
    room = BookableSpace.objects.create(makerspace=tenant.space, name="Room-" + uuid4().hex[:8])
    values = {"space": room, "member": tenant.member, "name": "Member", "email": "m@example.com", "phone": "123456789",
              "status": "confirmed", "starts_at": value - timedelta(hours=3), "ends_at": value + timedelta(hours=1)}
    values.update(shape)
    row = Booking.objects.create(**values)
    row.side = side
    return row


def _upcoming(tenant, value):
    return _booking(tenant, value, side="upcoming", ends_at=value)


def _past(tenant, value):
    return _booking(tenant, value, side="past", ends_at=value)


def _arrived(tenant, value):
    return _booking(tenant, value, side="milestone", arrived_at=value)


def _completed(tenant, value):
    return _booking(tenant, value, side="milestone", status="completed", ends_at=value)


def _pending_arrival(tenant, value):
    return _booking(tenant, value, side="milestone", status="pending", arrived_at=value)


def _history(invoke, tenant, at, row):
    return {item["space_name"] for item in invoke(tenant.space.pk, tenant.member, at)[row.side]}


def _milestones(invoke, tenant, at, row):
    membership = SimpleNamespace(makerspace_id=tenant.space.pk, user_id=tenant.member.pk)
    far = (at - timedelta(days=3650), at + timedelta(days=3650))
    return {item.record for item in invoke(SimpleNamespace(membership=membership), *far)}


_TABLE = (
    ("makerspaces.member_activity_service", "_bookings",
     ((_upcoming, "live_gte", ZERO), (_past, "due_lt", ZERO)), _history,
     {"expect": lambda row: row.space.name}),
    ("makerspaces.profile_activity_p2", "bookings",
     ((_arrived, "due_lte", ZERO), (_completed, "due_lte", ZERO), (_pending_arrival, "never", ZERO)), _milestones,
     {"expect": lambda row: f"bookings.Booking:{row.pk}"}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
DATABASE_CASES = set(CASES)
