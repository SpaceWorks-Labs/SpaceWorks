from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.bookings.models import BookableSpace, Booking
from apps.bookings.services import create_booking
from apps.machines.access_grants import can_use
from apps.machines.models import Machine, MachineAccessGrant
from apps.machines.models_membership_scope import MembershipMachineScope
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models import Payment
from tests.fixed_roles.helpers import staff_account
from tests.machines.eta_helpers import world
from tests.machines.test_requires_booking import bookable
from tests.payments.account_helpers import make_payer
from tests.return_helpers import authenticated_client


pytestmark = pytest.mark.django_db


def _pending(resource):
    resource.approval_mode = BookableSpace.ApprovalMode.APPROVE
    resource.save(update_fields=["approval_mode"])
    starts = timezone.now() + timedelta(days=2)
    return create_booking(resource, name="Booker", email="booker@example.test", phone="1234567890",
                          starts_at=starts, ends_at=starts + timedelta(hours=1))


def test_approval_rechecks_machine_admission_before_mutating():
    w = world("h3-approve-machine")
    machine = w.machines[0]
    booking = _pending(bookable(w, machine))
    assert booking.status == Booking.Status.PENDING
    Machine.objects.filter(pk=machine.pk).update(is_active=False)
    response = authenticated_client(w.staff).post(reverse("admin-booking-approve", args=[booking.pk]), {}, format="json")
    assert (response.status_code, response.data["code"]) == (409, "machine_retired")
    booking.refresh_from_db()
    assert booking.status == Booking.Status.PENDING
    assert not Payment.objects.filter(subject_type=Payment.SubjectType.BOOKING, subject_id=booking.pk).exists()
    assert not AuditLog.objects.filter(action="booking.approved", target_id=str(booking.pk)).exists()


def test_approval_refuses_machine_access_that_expired_after_submission():
    w = world("h3-machine-grant")
    machine = w.machines[0]
    resource = bookable(w, machine)
    resource.approval_mode = BookableSpace.ApprovalMode.APPROVE
    resource.save(update_fields=["approval_mode"])
    Machine.objects.filter(pk=machine.pk).update(open_to_all_members=False)  # access needs the grant here
    machine.refresh_from_db()
    member = make_payer("h3-machine-booker", w.space)
    now = timezone.now()
    grant = MachineAccessGrant.objects.create(makerspace=w.space, machine=machine, member=member,
        granted_by=w.staff, granted_at=now - timedelta(days=1), expires_at=now + timedelta(days=4))
    booking = create_booking(resource, actor=member, member=member, starts_at=now + timedelta(days=2),
                             ends_at=now + timedelta(days=2, hours=1))
    assert (booking.member_id, booking.space.machine_id, booking.status) == (member.pk, machine.pk, Booking.Status.PENDING)
    MachineAccessGrant.objects.filter(pk=grant.pk).update(expires_at=now - timedelta(minutes=1))
    assert can_use(member, machine, now=now) == (False, "machine_access_expired")
    result = authenticated_client(w.staff).post(reverse("admin-booking-approve", args=[booking.pk]), {}, format="json")
    assert (result.status_code, result.data.get("code")) == (403, "machine_access_expired"), result.data
    booking.refresh_from_db()
    assert booking.status == Booking.Status.PENDING
    assert not AuditLog.objects.filter(action="booking.approved", target_id=str(booking.pk)).exists()


def test_fleet_bookings_aggregate_scoped_machines_and_refuse_invalid_filter():
    w = world("h3-machine-bookings")
    first, second = [_pending(bookable(w, machine)) for machine in w.machines[:2]]
    manager = staff_account(w.space, "h3-machine-scope", "machine_manager")
    membership = MakerspaceMembership.staff_tracks.get(makerspace=w.space, user=manager)
    MembershipMachineScope.objects.create(membership=membership, machine=w.machines[0])
    url = reverse("admin-machine-bookings", args=[w.space.pk])
    response = authenticated_client(w.staff).get(url)
    assert (response.status_code, response.data.get("code")) == (200, None)
    assert [row["id"] for row in response.data["results"]] == [second.pk, first.pk]
    scoped = authenticated_client(manager)
    response = scoped.get(url)
    assert (response.status_code, response.data.get("code"), response.data["count"]) == (200, None, 1)
    assert [row["id"] for row in response.data["results"]] == [first.pk]
    invalid = scoped.get(url, {"machine": "invalid"})
    assert (invalid.status_code, invalid.data["code"]) == (400, "machine_filter_invalid")
