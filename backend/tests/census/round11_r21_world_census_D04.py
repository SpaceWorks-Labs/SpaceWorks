"""Round 21 shared heavy worlds (decision 760 rules; D04 round 21): events programme fixtures the events suites already use, in a NON-UTC space.

* ``shift_world(case, patch)``  ``tests/events/programme/contributions/helpers.setup_shift`` (open event, volunteer posting, one shift, two approved
  volunteers, the contributor ports double, a staff ``issuer``) in America/New_York (the space AND the event's own ``timezone_name``). ``end`` = the scenario day's New York local midnight. The ports
  global is restored by ``patch``; clocks are frozen per probe with ``freeze``.
* ``add_shift(world, starts, ...)`` / ``new_volunteer(world)`` / ``signup(world, shift, ...)``: further persisted rows of that world.
* ``probes(case)``  the three clocks ``end - 1us``, ``end``, ``end + 1us``.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.conf import settings as django_settings

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)


def probes(case):
    end = case.bounds[1]
    return end, (end - EDGE, end, end + EDGE)


def shift_world(case, patch):
    from apps.events.contributions import ports as ports_module
    from apps.events.contributions.models import EventRolePosting, EventShift
    from apps.events.models import Event
    from apps.makerspaces.models import Makerspace
    from tests.events.programme.contributions.helpers import setup_shift

    patch.setattr(django_settings, "PII_ENCRYPTION_ENABLED", False, raising=False)
    patch.setattr(ports_module, "_adapter", ports_module._adapter)  # setup_shift installs the double; undo restores the old one
    space, event, posting, shift, users, roles, adapter = setup_shift(NS())
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    end = case.bounds[1]
    Event.objects.filter(pk=event.pk).update(starts_at=end - 30 * DAY, ends_at=end + 30 * DAY, timezone_name="America/New_York")
    EventRolePosting.objects.filter(pk=posting.pk).update(opens_at=end - 30 * DAY, closes_at=end + 30 * DAY)
    EventShift.objects.filter(pk=shift.pk).update(starts_at=end + 5 * DAY, ends_at=end + 5 * DAY + 4 * HOUR,
                                                  signup_deadline=end + 5 * DAY, capacity=0)
    for row in (space, event, posting, shift):
        row.refresh_from_db()
    return NS(space=space, event=event, posting=posting, shift=shift, users=users, roles=roles, adapter=adapter,
              issuer=adapter.issuer, end=end)


def add_shift(world, starts, *, length=4 * HOUR, deadline=None, **values):
    from apps.events.contributions.models import EventShift
    base = dict(event=world.event, makerspace=world.space, posting=world.posting, starts_at=starts, ends_at=starts + length,
                signup_deadline=deadline or starts, task="Census shift", capacity=0, waitlist_enabled=True, approval_required=False)
    base.update(values)
    return EventShift.objects.create(**base)


def new_volunteer(world, *, state="approved"):
    """A fresh active member with an approved volunteer application on the posting (the double accepts them as audience)."""
    from apps.events.contributions.models import EventRoleAssignment
    from tests.events.ticketing_helpers import account
    user = account("r21-" + uuid4().hex[:10])
    world.adapter.users.append(user)
    role = EventRoleAssignment.objects.create(event=world.event, makerspace=world.space, posting=world.posting, member=user,
                                              role="volunteer", state=state, approved_by=world.issuer)
    return user, role


def signup(world, shift, user, role, state):
    from apps.events.contributions.models import EventShiftSignup
    return EventShiftSignup.objects.create(event=world.event, makerspace=world.space, shift=shift, assignment=role, member=user, state=state)


def apply_payload(shift, role):
    return {"operation_id": uuid4(), "expected_version": shift.version, "role_assignment_id": role.pk}


def staff_payload(row):
    return {"operation_id": uuid4(), "expected_version": row.version}


__all__ = ["DAY", "HOUR", "NS", "EDGE", "add_shift", "apply_payload", "freeze", "new_volunteer", "probes", "shift_world", "signup",
           "staff_payload"]
