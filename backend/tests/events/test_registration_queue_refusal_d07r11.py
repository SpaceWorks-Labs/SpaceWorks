"""D07-R11 (593(1), 733, 448): the registration queue refuses staff standing without event authority.

`EventRegistrationQueueView` answered every caller who could manage no event registration in the space with the flat 404
used for "unknown or foreign space". A staff member WITH standing there (a Booking Manager) holds no event authority, so
the rule is 403 `permission_denied` after the Events switch; an Event Manager of a space with no events yet, an actor with no
standing and a foreign space keep the 404 (never an existence oracle).
"""
import pytest
from django.urls import reverse

from tests.fixed_roles.helpers import staff_account
from tests.makerspaces.test_membership_j1 import space
from tests.module_helpers import disable_module
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _get(actor, makerspace):
    return authenticated_client(actor).get(reverse("admin-event-registration-queue", args=[makerspace.pk]))


@pytest.fixture
def home():
    item = space("d07r11-queue")
    item.enabled_modules = sorted({*item.enabled_modules, "events"})
    item.save(update_fields=["enabled_modules"])
    return item


def test_standing_staff_without_event_authority_gets_403(home):
    assert _get(staff_account(home, "d07r11-queue-booker", "booking_manager"), home).status_code == 403


def test_event_manager_of_an_empty_space_keeps_the_404(home):
    assert _get(staff_account(home, "d07r11-queue-em", "event_manager"), home).status_code == 404


def test_no_standing_keeps_the_404(home):
    away = space("d07r11-queue-away")
    assert _get(staff_account(away, "d07r11-queue-away-sm", "space_manager"), home).status_code == 404


def test_events_off_is_the_surface_404_before_the_403(home):
    booker = staff_account(home, "d07r11-queue-off", "booking_manager")
    disable_module(home, "events")
    assert _get(booker, home).status_code == 404
