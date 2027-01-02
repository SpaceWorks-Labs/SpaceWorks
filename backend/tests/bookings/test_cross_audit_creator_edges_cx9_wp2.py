"""CX9 WP2: mixed booking admissions share capacity; linked machines keep their gates."""
from itertools import combinations
from datetime import timedelta

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.bookings.models import Booking
from apps.machines.models import Machine, MachineType
from apps.payments.models import Payment
from tests.bookings.test_booking_limits_cx7_p4b import create, setup, snapshot
from tests.limits_0120.creator_races_cx7 import race_creators
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]
PAIRS = list(combinations(("member", "staff", "house", "organization", "restore"), 2))


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("first,second", PAIRS)
def test_different_creators_compete_for_one_live_booking_slot(first, second, settings):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    w = setup("restore", "bookings")
    # Restore needs its original cancelled row. Other admissions use a different window.
    w[0].resource_limit_overrides = {"bookings": 1}
    w[0].save(update_fields=["resource_limit_overrides"])
    outcomes = race_creators(lambda index: create(w, (first, second)[index], index))
    assert outcomes == [(201, "created"), (400, "limit_reached")]
    assert Booking.objects.filter(space=w[2], status="confirmed").count() == 1
    assert Payment.objects.filter(makerspace=w[0]).count() == 0
    assert sum(AuditLog.objects.filter(makerspace=w[0], action=action).count()
               for action in ("booking.created", "booking.restored")) == 3  # two seeded cancellations + winner


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("kind", ["staff", "house", "organization"])
@pytest.mark.parametrize("key,code", [("machines", "feature_disabled"),
                                     ("machines.time_booking", "feature_disabled")])
def test_linked_machine_booking_creators_refuse_switch_before_any_write_and_restore(native, kind, key, code):
    w = setup(kind, "bookings")
    space, staff, room, member, org, _ = w
    space.resource_limit_overrides = {}
    space.enabled_modules = sorted(set(space.enabled_modules) | {"machines"})
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.time_booking"})
    space.save(update_fields=["resource_limit_overrides", "enabled_modules", "enabled_features"])
    machine_type = MachineType.objects.create(makerspace=space, slug="wp2-linked", name="Linked machine type")
    machine = Machine.objects.create(makerspace=space, machine_type=machine_type, name="Linked machine", open_to_all_members=True)
    room.machine, room.machine_type, room.kind = machine, machine_type, "machine"
    room.save(update_fields=["machine", "machine_type", "kind"])
    client = client_for(staff, space, native)
    start = timezone.now() + timedelta(days=3)
    body = {"starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=1)).isoformat()}
    route = "admin-space-organization-booking" if kind == "organization" else "admin-space-booking-list"
    body.update({"organization_id": org.pk, "contact_member_id": member.pk} if kind == "organization"
                else {"house": True} if kind == "house" else {"member_id": member.pk})
    url = reverse(route, args=[room.pk])
    field = "enabled_features" if "." in key else "enabled_modules"
    original = list(getattr(space, field))
    setattr(space, field, [item for item in original if item != key])
    space.save(update_fields=[field])
    before = snapshot()
    with no_domain_writes():
        refused = client.post(url, body, format="json")
    assert response_pair(refused) == (404, code)
    assert snapshot() == before
    setattr(space, field, original)
    space.save(update_fields=[field])
    restored = client.post(url, body, format="json")
    assert response_pair(restored) == (201, None), restored.data
    booking = Booking.objects.get(pk=restored.data["id"])
    assert (booking.space_id, booking.status, booking.member_id, booking.is_house) == (
        room.pk, "confirmed", None if kind == "house" else member.pk, kind == "house")
    assert AuditLog.objects.filter(makerspace=space, action="booking.created").count() == 1
    assert Payment.objects.filter(makerspace=space).count() == 0
