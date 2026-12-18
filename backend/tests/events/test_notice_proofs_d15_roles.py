"""D15 (decision 626): the contributor-application receipt `role.submit` reaches the contributor once, on submit only."""
from uuid import uuid4

import pytest
from django.http import Http404

from apps.events.contributions.role_workflow import edit
from apps.integrations.models_contract import NotificationEnvelope
from tests.events.test_manual_role_submission_wave_i import world
from tests.events.ticketing_helpers import account

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_notifications]


def receipts(row):
    return list(NotificationEnvelope.objects.filter(source_kind="events.role_assignment", source_id=str(row.pk),
        event="role.submit").values_list("event", "recipient_id"))


@pytest.mark.parametrize("role", ["judge", "mentor", "volunteer"])
def test_submitting_a_contribution_notifies_the_contributor_once_and_a_replay_or_outsider_none(settings, role):
    _, event, owner, row, body = world(settings, role)
    assert receipts(row) == []
    submit = {**body, "operation_id": uuid4()}
    edit(actor=owner, event_id=event.pk, assignment_id=row.pk, payload=submit, submit=True)
    assert receipts(row) == [("role.submit", owner.pk)]
    edit(actor=owner, event_id=event.pk, assignment_id=row.pk, payload=submit, submit=True)  # same operation: replayed
    assert receipts(row) == [("role.submit", owner.pk)]
    with pytest.raises(Http404):
        edit(actor=account(f"d15-role-outsider-{role}"), event_id=event.pk, assignment_id=row.pk,
             payload={**body, "operation_id": uuid4()}, submit=True)
    assert receipts(row) == [("role.submit", owner.pk)]
