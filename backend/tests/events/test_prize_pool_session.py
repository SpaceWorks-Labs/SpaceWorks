"""The prize pool page shows what was paid, held as tax and still owed: payee money, so only for an interactive session."""
import pytest

from apps.events.hackathons.admission_models import HackathonConfig
from tests.events.checkin_helpers import make_event
from tests.l5_local.helpers import setup, switch
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("payouts_on", [True, False])
def test_a_device_is_refused_for_its_session_and_a_browser_reads_the_pool(payouts_on):
    space, manager, _payer = setup("prize-pool-session")
    switch(space, "events.prize_payouts", on=payouts_on)
    switch(space, "events.hackathons")
    event = make_event(space)
    HackathonConfig.objects.create(event=event, enabled=True)
    url = f"/api/v1/admin/events/{event.pk}/prize-pool/"
    refused = client_for(manager, space, True).get(url)
    assert (refused.status_code, refused.data["code"]) == (403, "full_session_required")
    answer = client_for(manager, space, False).get(url)
    assert answer.status_code == (200 if payouts_on else 404), answer.data
