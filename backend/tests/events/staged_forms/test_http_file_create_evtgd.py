"""EVT-GAP-D: the stage-form file reservation route (`member-event-stage-file-create`) on a published, completed and cancelled event.

Same contract as the draft/save/submit routes (`test_http_states_evtgd.py`): a presigned staging reservation is made on a
published and on a completed event (201, one asset row, one cleanup row, the signed key is the STAGING key); a cancelled
event refuses with 409 `event_cancelled` and reserves nothing.
"""
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events.models import Event
from apps.events.staged_forms.upload_models import StageFileCleanup, StageFormAsset
from .test_uploads import stage_upload  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("status", ["published", "completed", "cancelled"])
def test_stage_file_reservation_is_made_unless_the_event_is_cancelled(stage_upload, status):  # noqa: F811
    env, row, assignment, signed = stage_upload
    client = APIClient()
    client.force_authenticate(env.owner)
    Event.objects.filter(pk=env.event.pk).update(status=status)
    key = str(uuid4())
    body = {"operation_id": key, "expected_version": assignment.version, "expected_response_version": assignment.response.version,
            "question_id": "file", "size_bytes": 128, "mime": "image/png", "filename": "private-filename.png"}
    response = client.post(reverse("member-event-stage-file-create", kwargs={
        "makerspace_id": env.space.pk, "pk": env.event.pk, "stage_form_id": row.pk}), body, format="json", HTTP_IDEMPOTENCY_KEY=key)
    if status == "cancelled":
        assert (response.status_code, response.data["code"]) == (409, "event_cancelled"), response.data
        assert not StageFormAsset.objects.exists() and not StageFileCleanup.objects.exists() and signed == []
        return
    assert response.status_code == 201, response.json()
    assert response.json()["filename"] == "private-filename.png"
    asset = StageFormAsset.objects.get(pk=response.data["asset_id"])
    assert signed[0].staging.key == asset.staging_key != asset.object_key
    assert StageFormAsset.objects.count() == StageFileCleanup.objects.count() == 1
    detail = client.get(reverse("member-event-stage-file-detail", kwargs={
        "makerspace_id": env.space.pk, "pk": env.event.pk, "stage_form_id": row.pk, "asset_id": asset.pk,
    }))
    assert detail.status_code == 200, detail.json()
    assert detail.json()["filename"] == "private-filename.png"
