"""D07-R11 (593(1), 733, 448): the admin reimbursement surfaces refuse standing staff without finance/review authority.

`http.admin_event` resolved the event through a scoped lookup first, so a Booking Manager of the event's own space was
told 404 "No Event matches the given query" - the answer an unknown or foreign id gets. Now: staff standing in the event's
space without `view_finance` or review authority is 403 after the Events and Reimbursements switches; an actor with no
standing, a participant and a missing id keep the uniform 404.
"""
import pytest

from apps.event_reimbursements.views_admin import ProgrammeView, RequestListView
from tests.accounts.test_reauthentication import request as session_request
from tests.event_reimbursements.test_privacy import call
from tests.fixed_roles.helpers import staff_account

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_event_reimbursements]


def _get(view, user, pk):
    req = session_request(user)
    req.method = "GET"
    return call(view, req, pk=pk)


@pytest.mark.parametrize("view", [ProgrammeView, RequestListView])
def test_standing_staff_without_finance_or_review_authority_gets_403(world, view):
    booker = staff_account(world.space, "d07r11-reimb-booker", "booking_manager")
    assert _get(view, booker, world.event.pk).status_code == 403


@pytest.mark.parametrize("view", [ProgrammeView, RequestListView])
def test_no_standing_and_missing_ids_keep_the_uniform_404(world, make_world, view):
    foreign = make_world()
    stranger = staff_account(foreign.space, "d07r11-reimb-stranger", "space_manager")
    assert _get(view, stranger, world.event.pk).status_code == 404
    assert _get(view, world.manager, 10**9).status_code == 404
    assert _get(view, staff_account(world.space, "d07r11-reimb-b2", "booking_manager"), 10**9).status_code == 404


@pytest.mark.parametrize("view", [ProgrammeView, RequestListView])
def test_reimbursements_off_is_the_surface_404_before_the_403(world, view):
    booker = staff_account(world.space, "d07r11-reimb-off", "booking_manager")
    world.space.enabled_modules = ["events", "request_workflow"]
    world.space.save(update_fields=["enabled_modules"])
    assert _get(view, booker, world.event.pk).status_code == 404
