"""D07: the event stage-form list asks for `edit_details` on that event before it lists anything."""
import pytest
from django.urls import reverse

from tests.census.inventory_census_D07 import clients_for
from tests.events.checkin_helpers import make_event
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import live_space
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_auth, pytest.mark.area_events]


# An event id is staff-addressed (decisions 625, 733): a person with no staff role gets the uniform 403 whether or not
# the event exists, so the answer is compared with that of a missing id.
@pytest.mark.parametrize("who,status", [("space_manager", 200), ("machine_manager", 403), ("member", 403),
                                        ("foreign", 403)])
def test_the_stage_form_list_refuses_without_the_event_right(who, status):
    space = live_space("d07-stage-list", {"events", "member_accounts"})
    event = make_event(space)
    if who == "member":
        actor = community_member(space, "stage-member").user
    elif who == "foreign":
        other = live_space("d07-stage-list-other", {"events", "member_accounts"})
        actor = staff_account(other, "d07-stage-foreign", "space_manager")
    else:
        actor = staff_account(space, "d07-stage-actor", who)
    url = reverse("admin-event-stage-form-list", kwargs={"pk": event.pk})
    client = clients_for(actor, space)["browser"]

    response = client.get(url)
    assert response.status_code == status
    if who in {"member", "foreign"}:
        missing = client.get(reverse("admin-event-stage-form-list", kwargs={"pk": event.pk + 100_000}))
        assert (missing.status_code, missing.content) == (response.status_code, response.content)
