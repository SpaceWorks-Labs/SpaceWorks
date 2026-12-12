from uuid import uuid4

import pytest

from apps.events.models import EventCommandReceipt
from apps.events.submissions.models_stages import SubmissionStage
from tests.events.collab_helpers import make_staff
from tests.events.ticketing_helpers import event_space, open_event
from tests.stage4.helpers import bearer_client
from tests.submit_content_local.stage_helpers import stage
from tests.submit_content_local.test_stage_authority import programme  # noqa: F401


@pytest.mark.django_db
def test_shortlist_promotion_conceals_foreign_stage_like_a_missing_stage(programme):
    home, event = programme
    away_event = open_event(event_space("promotion-foreign-stage"))
    foreign = stage(away_event, shortlist_after=True)
    local = stage(event, shortlist_after=True)
    missing = max(local.pk, foreign.pk) + 1
    assert not SubmissionStage.objects.filter(pk=missing).exists()

    client = bearer_client(make_staff(home))
    operation_ids = []

    def promote(stage_id):
        operation_id = str(uuid4())
        operation_ids.append(operation_id)
        body = {"operation_id": operation_id, "withdrawn_submission_id": 1}
        return client.post(
            f"/api/v1/admin/events/{event.pk}/submission-stages/{stage_id}/shortlist/promote/",
            body, format="json", HTTP_IDEMPOTENCY_KEY=operation_id)

    foreign_response, missing_response = promote(foreign.pk), promote(missing)
    for response in (foreign_response, missing_response):
        assert (response.status_code, response.data["code"]) == (404, "not_found"), response.data
    assert foreign_response.content == missing_response.content

    local_response = promote(local.pk)
    assert (local_response.status_code, local_response.data["code"]) == (409, "invalid_transition"), local_response.data
    assert not EventCommandReceipt.objects.filter(event=event, operation_uuid__in=operation_ids).exists()
