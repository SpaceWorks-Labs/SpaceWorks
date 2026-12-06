"""Machine time needs both areas. A plain room needs bookings alone."""

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.bookings.models import Booking, BookableSpace
from apps.machines.models import Machine, MachineType
from apps.payments.models import Payment
from tests.maintenance.l16_helpers import tomorrow
from tests.modules.family_helpers import family_space
from tests.modules.test_switch_matrix_objects_rest_support import switch
from tests.return_helpers import authenticated_client, make_member

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("bookings_on", [False, True])
@pytest.mark.parametrize("machines_on", [False, True])
def test_machine_linked_and_plain_rooms_keep_their_distinct_booking_gates(bookings_on, machines_on):
    space = family_space("mm2-booking-machine", "bookings", "machines")
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.time_booking"})
    space.save(update_fields=["enabled_features"])
    manager = make_member("mm2-booking-machine-manager", space)
    kind = MachineType.objects.create(makerspace=space, slug="mm2-laser", name="Laser")
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Laser A")
    linked = BookableSpace.objects.create(
        makerspace=space, name="Laser time", machine=machine, machine_type=kind,
        approval_mode=BookableSpace.ApprovalMode.INSTANT,
    )
    plain = BookableSpace.objects.create(
        makerspace=space, name="Meeting room", approval_mode=BookableSpace.ApprovalMode.INSTANT,
    )
    if not bookings_on:
        switch(space, "bookings")
    if not machines_on:
        switch(space, "machines")
    api = authenticated_client(manager)
    starts, ends = tomorrow()
    body = {"house": True, "starts_at": starts.isoformat(), "ends_at": ends.isoformat()}

    created = []
    plain_code = None if bookings_on else "module_disabled"
    linked_code = "feature_disabled" if bookings_on and not machines_on else plain_code
    for room, expected_code in ((linked, linked_code), (plain, plain_code)):
        route = reverse("admin-space-booking-list", args=[room.pk])
        response = api.post(route, body, format="json")
        rows = Booking.objects.filter(space=room)
        if expected_code is None:
            assert (response.status_code, response.data["status"]) == (201, "confirmed")
            assert rows.get().pk == response.data["id"]
            created.append(str(response.data["id"]))
        else:
            assert (response.status_code, response.data["code"]) == (404, expected_code)
            assert not rows.exists()
    response = api.get(reverse("admin-machine-detail", args=[machine.pk]))
    if machines_on:
        assert (response.status_code, response.data["id"]) == (200, machine.pk)
    else:
        assert (response.status_code, response.data["code"]) == (404, "module_disabled")
    linked.refresh_from_db()
    assert (linked.machine_id, linked.machine_type_id) == (machine.pk, kind.pk)
    assert not Payment.objects.filter(makerspace=space).exists()
    assert set(AuditLog.objects.filter(makerspace=space, action="booking.created").values_list(
        "target_id", flat=True,
    )) == set(created)
