"""Round 11 lane ``mm`` (decision 760): the ONE shared persisted machines world every ``round11_mm_NN`` shard reuses.

``machines_world(case)`` builds, per call, a New York makerspace (``seed_world``: every module and live
switch on, a Space Manager account as ``staff``), a machine type, an active machine, and an active member
(a second account with a community membership through ``make_membership``), plus a ``stranger`` world in
another tenant so scoping assertions have something to leak. The row helpers below store a row at an
absolute instant, so each proof can place a field exactly on a boundary of the scenario day
(``case.bounds`` = the next-local-midnight pair, never the UTC midnight in any of the five scenarios).
"""
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from django.utils import timezone

from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import EDGE


@dataclass
class MachinesWorld:
    space: object
    staff: object
    member: object
    membership: object
    kind: object
    machine: object
    stranger: object
    start: datetime
    end: datetime


def new_member(space, tag="member"):
    from apps.accounts.models import User
    from tests.accounts.account_factories import make_membership

    name = f"{tag}-{uuid4().hex[:10]}"
    user = User.objects.create_user(username=name, email=f"{name}@example.test", display_name=name,
                                    access_status=User.AccessStatus.ACTIVE, role="requester")
    return user, make_membership(user, space)


def new_machine(space, tag="m", kind=None, **values):
    from apps.machines.models import Machine, MachineType

    suffix = uuid4().hex[:8]
    kind = kind or MachineType.objects.create(makerspace=space, name=f"Census {tag} {suffix}",
                                              slug=f"census-{tag}-{suffix}")
    return kind, Machine.objects.create(makerspace=space, machine_type=kind, name=f"Census {tag} {suffix}", **values)


def machines_world(case, tag="m"):
    base, stranger = seed_world(case.now), seed_world(case.now)
    member, membership = new_member(base.space)
    kind, machine = new_machine(base.space, tag)
    start, end = case.bounds
    return MachinesWorld(base.space, base.actor, member, membership, kind, machine, stranger, start, end)


def clock(patch, at):
    """Freeze ``django.utils.timezone.now`` (the clock every product ``timezone.now()`` call reads)."""
    patch.setattr(timezone, "now", lambda: at)


def local_clock(patch, at):
    """Freeze the wall clock ``makerspaces.local_time.local_now`` reads (``datetime.now(utc)``), the space's own 'today'."""
    from apps.makerspaces import local_time

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return at if tz is None else at.astimezone(tz)

    patch.setattr(local_time, "datetime", Frozen)


def edges3(case):
    end = case.bounds[1]
    return (end - EDGE, end, end + EDGE)


def downtime(machine, started, ended=None, *, expected_back=None, kind="maintenance"):
    """A downtime row stored at absolute instants (``started_at`` is auto_now_add, so it is rewritten by update)."""
    from apps.machines.models import MachineDowntime

    row = MachineDowntime.objects.create(makerspace_id=machine.makerspace_id, machine=machine, kind=kind,
                                         expected_back_at=expected_back)
    MachineDowntime.objects.filter(pk=row.pk).update(started_at=started, ended_at=ended)
    row.refresh_from_db()
    return row


def bookable(space, machine, kind):
    from apps.bookings.models import BookableSpace

    return BookableSpace.objects.create(makerspace=space, name=f"{machine.name} time", machine=machine,
                                        machine_type=kind, kind=BookableSpace.Kind.MACHINE,
                                        approval_mode=BookableSpace.ApprovalMode.INSTANT)


def booking(resource, member, starts_at, ends_at, **values):
    from apps.bookings.models import Booking

    return Booking.objects.create(space=resource, member=member, name="Booker", email="b@example.com",
                                  phone="1234567890", starts_at=starts_at, ends_at=ends_at, **values)


def live_session(w, started_at, *, machine=None, member=None):
    from apps.machines.models import MachineSession

    machine = machine or w.machine
    return MachineSession.objects.create(makerspace=w.space, machine=machine, machine_type=machine.machine_type,
                                         member=member or w.member, source=MachineSession.Source.STAFF,
                                         started_at=started_at, started_by=w.staff)


def presence(w, started_at, expires_at, *, ended_at=None, account=None):
    from apps.presence.models import PresenceSession

    account = account or w.member
    return PresenceSession.objects.create(account=account, member=account, makerspace=w.space, status="visiting",
                                          started_at=started_at, expires_at=expires_at, ended_at=ended_at)


def supervised(w, opened_at, *, closed_at=None):
    from apps.machines.models import SupervisedSession

    return SupervisedSession.objects.create(makerspace=w.space, machine=w.machine, instructor=w.staff,
                                            opened_at=opened_at, closed_at=closed_at)


def cert_type(w, name="Census cert", **values):
    from apps.machines.models import CertificationType

    return CertificationType.objects.create(makerspace=w.space, machine_type=w.kind, name=name, **values)


def cert_grant(cert, membership, *, granted_at, expires_at=None):
    from apps.machines.models import CertificationGrant

    return CertificationGrant.objects.create(certification_type=cert, membership=membership, granted_at=granted_at,
                                             expires_at=expires_at)


def access_grant(w, *, expires_at=None, machine=None):
    from apps.machines.models import MachineAccessGrant

    return MachineAccessGrant.objects.create(makerspace=w.space, member=w.member, machine=machine or w.machine,
                                             granted_at=w.start, expires_at=expires_at)
