import pytest

from tests.bookings.test_booking_admission_readiness import machine_world, preview


@pytest.mark.django_db
def test_retired_machine_blocks_readiness_without_a_maintenance_link():
    world = machine_world("audit-ready-retired")
    world.machine.is_active = False
    world.machine.save(update_fields=["is_active"])

    response = preview(world, member=False)

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["ready"] is False
    assert body["maintenance_link"] is None
    assert {"code": "machine_repair", "state": "blocked",
            "detail": "This machine is retired and cannot be booked."} in body["checks"]
