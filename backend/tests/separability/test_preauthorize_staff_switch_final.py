"""Final integration (D13): the switch read INSIDE the refusal branch of `preauthorize_staff` (D07-DEFECTS-2, decision 593).

For staff who hold standing but no booking authority the function answers the surface's module switch FIRST, then 403:
the bookings module on -> 403 (`deny_local`); the module off -> the typed 404 switch refusal. No standing stays 404 either way.
This line (`require_module(maker, "bookings")` before `deny_local`) runs exactly while `can` is False, which includes the module
being off, so it is a real on/off reader, proved here rather than N/A."""
from datetime import timedelta

import pytest
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db(transaction=True)


def _world(slug):
    from apps.bookings.models import Booking
    from tests.bookings.staff_grant_helpers import grant_fixture
    space, _manager, _delegate, resource, _grant, borrower = grant_fixture("manage_reservations", slug=slug)
    start = timezone.now() + timedelta(days=1)
    booking = Booking.objects.create(space=resource, member=borrower, name="Borrower", email=borrower.email,
                                     starts_at=start, ends_at=start + timedelta(hours=1))
    return space, booking


def _call(space, actor, booking):
    from apps.makerspaces.models import Makerspace
    from apps.separability.equipment_context_bridge import preauthorize_staff
    return preauthorize_staff(Makerspace.objects.get(pk=space.pk), actor, None, booking.pk)


def test_standing_without_authority_is_403_with_the_module_on_and_the_typed_switch_404_when_it_is_off():
    from apps.makerspaces.guards import SurfaceOff
    space, booking = _world("pre-sw")
    handover = staff_account(space, "pre-sw-handover", "handover")
    stranger = staff_account(make_space("pre-sw-away"), "pre-sw-away", "space_manager")
    with pytest.raises(PermissionDenied):
        _call(space, handover, booking)
    with pytest.raises(Http404):
        _call(space, stranger, booking)
    space.enabled_modules = [key for key in (space.enabled_modules or []) if key != "bookings"]
    space.save(update_fields=["enabled_modules"])
    with pytest.raises(SurfaceOff):  # the switch answers before the 403 (448/673)
        _call(space, handover, booking)


def test_the_events_branch_answers_the_same_way():
    from apps.makerspaces.guards import SurfaceOff
    from apps.makerspaces.models import Makerspace
    from apps.separability.equipment_context_bridge import preauthorize_staff
    from tests.events.checkin_helpers import make_event, register
    from tests.return_helpers import make_member
    space = make_space("pre-sw-ev")
    registration = register(make_event(space), make_member("pre-sw-ev-member", space))
    handover = staff_account(space, "pre-sw-ev-handover", "handover")

    def call():
        return preauthorize_staff(Makerspace.objects.get(pk=space.pk), handover, registration.pk, None)
    with pytest.raises(PermissionDenied):
        call()
    space.enabled_modules = [key for key in (space.enabled_modules or []) if key != "events"]
    space.save(update_fields=["enabled_modules"])
    with pytest.raises(SurfaceOff):
        call()
