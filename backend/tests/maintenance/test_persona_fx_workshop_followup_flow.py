"""persona-fx-workshop F12 through the real services and tables (needs PostgreSQL)."""

from datetime import datetime, timedelta, timezone as utc

import pytest

from rest_framework.exceptions import ValidationError

from apps.integrations.models_contract import NotificationEnvelope
from apps.maintenance.incidents import action_notices, services
from apps.maintenance.incidents.models import Incident
from tests.maintenance.l16_helpers import switch, world
from tests.return_helpers import make_member

pytestmark = pytest.mark.django_db(transaction=True)


def test_assigning_a_follow_up_tells_the_assignee_and_the_sweep_finds_it_once_due():
    w = world("fxw-action")
    helper = make_member("fxw-helper", w.space)  # a Space Manager may triage every incident
    switch(w.space, on=("safety.incidents",))
    w.space.refresh_from_db()
    incident = Incident.objects.create(makerspace=w.space, title="Cut hand", reporter=w.manager, area="machines")
    now = datetime(2027, 1, 4, 12, tzinfo=utc.utc)
    action = services.add_action(w.manager, incident, description="Fix the guard", assignee=helper,
                                 due_date=(now + timedelta(days=1)).date())
    row = NotificationEnvelope.objects.get(event="incident_action_assigned")
    assert row.recipient_id == helper.pk and action_notices.eligible(row)
    for outsider in (w.tech, w.im):  # r2 F4: neither may open this incident, so neither can follow it up
        with pytest.raises(ValidationError) as refused:
            services.add_action(w.manager, incident, description="Look at it", assignee=outsider)
        assert str(refused.value.detail["assignee_id"]) == "Choose a member of this space."
    services.add_action(w.manager, incident, description="My own", assignee=w.manager)
    assert NotificationEnvelope.objects.filter(event="incident_action_assigned").count() == 1

    assert [item.subject for item in action_notices._discover(w.space, now, 10, None)] == [f"{action.pk}:2027-01-05"]
    assert not list(action_notices._discover(w.space, now - timedelta(days=1), 10, None))
    services.set_action_done(w.manager, action, done=True)
    assert not action_notices.eligible(row)
    assert not list(action_notices._discover(w.space, now, 10, None))
