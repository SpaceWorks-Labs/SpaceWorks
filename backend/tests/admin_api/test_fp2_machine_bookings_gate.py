from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.bookings.models import Booking
from apps.bookings.services import cancel_booking
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.makerspaces.guards import SurfaceOff
from tests.fixed_roles.helpers import staff_account
from tests.machines.test_flow_audit_mach import _bookable
from tests.modules.switch_matrix_helpers import live_space
from tests.return_helpers import authenticated_client, make_user

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "modules,features,role,expected",
    [
        ({"bookings"}, set(), "local", (404, "module_disabled", "machines")),
        ({"machines"}, set(), "local", (404, "module_disabled", "bookings")),
        ({"machines", "bookings"}, set(), "local", (404, "feature_disabled", "machines.time_booking")),
        ({"machines", "bookings"}, {"machines.time_booking"}, "local", (403, "permission_denied", None)),
        ({"machines", "bookings"}, {"machines.time_booking"}, "foreign", (404, "not_found", None)),
        ({"machines", "bookings"}, {"machines.time_booking"}, "manager", (200, None, None)),
    ],
)
def test_machine_booking_list_gate(modules, features, role, expected):
    space = live_space("fp2-machine-bookings", modules, features)
    authority_space = live_space("fp2-machine-away", set(), set()) if role == "foreign" else space
    actor = staff_account(
        authority_space, "fp2-machine-staff", "inventory_manager" if role == "local" else "space_manager",
    )
    before = AuditLog.objects.count(), Booking.objects.count()
    response = authenticated_client(actor).get(reverse("admin-machine-bookings", args=[space.pk]))
    body = response.json()
    assert (response.status_code, body.get("code"), body.get("module") or body.get("feature")) == expected
    if role == "manager":
        assert body["results"] == []
    assert (AuditLog.objects.count(), Booking.objects.count()) == before


def test_disabled_bookings_precedes_cancelled_status_in_member_workflow():
    _, space, room = _bookable("fp2-booking-cancel")
    member = make_user("fp2-booking-member")
    starts = timezone.now() + timedelta(days=2)
    booking = Booking.objects.create(
        space=room, member=member, name="Ada", email=member.email,
        starts_at=starts, ends_at=starts + timedelta(hours=1), status=Booking.Status.CANCELLED,
    )
    space.enabled_modules = sorted(set(space.enabled_modules) - {"bookings"})
    space.save(update_fields=["enabled_modules"])
    before = AuditLog.objects.count(), booking.calendar_sequence, booking.cancelled_at

    with pytest.raises(SurfaceOff) as failure:
        cancel_booking(booking, actor=member, member_cancel=True)
    response = workflow_exception_handler(failure.value, {})
    assert (response.status_code, response.data["code"], response.data["module"]) == (404, "module_disabled", "bookings")
    booking.refresh_from_db()
    assert booking.status == Booking.Status.CANCELLED
    assert (AuditLog.objects.count(), booking.calendar_sequence, booking.cancelled_at) == before
