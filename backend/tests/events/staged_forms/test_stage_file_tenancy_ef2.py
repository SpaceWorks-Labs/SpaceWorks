"""EVT-FINISH-2 tenancy of the stage-file routes (create, complete, delete) (decisions 733, 1204, 1215, 1232).

The owner of the assignment is the HOME CONTROL on every route: reserve 201, complete 202, delete 200. An account with no
standing on the event answers a real stage form and asset exactly like a missing event id (404 `not_found`, identical body), and
the refusal reserves, completes and deletes nothing (decision 1204: no standing is refused before any sub-object is read).
"""
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events.staged_forms.upload_models import StageFormAsset
from tests.modules.switch_matrix_object_helpers import response_pair
from .test_uploads import stage_upload  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
MISSING = 2147483647


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _reserve(client, env, row, assignment, key=None):
    key = key or str(uuid4())
    body = {"operation_id": key, "expected_version": assignment.version,
            "expected_response_version": assignment.response.version, "question_id": "file", "size_bytes": 128,
            "mime": "image/png", "filename": "private-filename.png"}
    return client.post(reverse("member-event-stage-file-create", kwargs={
        "makerspace_id": env.space.pk, "pk": env.event.pk, "stage_form_id": row.pk}), body, format="json",
        HTTP_IDEMPOTENCY_KEY=key)


def test_stage_file_routes_answer_a_stranger_exactly_like_a_missing_event(stage_upload):  # noqa: F811
    env, row, assignment, _signed = stage_upload
    owner = _client(env.owner)
    stranger = _client(get_user_model().objects.create_user(username="ef2-stage-stranger", account_kind="member"))
    kept, completed = _reserve(owner, env, row, assignment), _reserve(owner, env, row, assignment)
    assert kept.status_code == completed.status_code == 201, (kept.data, completed.data)
    kept_id, completed_id = kept.data["asset_id"], completed.data["asset_id"]
    assert StageFormAsset.objects.count() == 2
    before = sorted(StageFormAsset.objects.values_list("pk", "state", "version"))

    def kwargs(pk=env.event.pk, **extra):
        return {"makerspace_id": env.space.pk, "pk": pk, "stage_form_id": row.pk, **extra}
    key = str(uuid4())
    real = _reserve(stranger, env, row, assignment, key)
    absent = stranger.post(reverse("member-event-stage-file-create", kwargs=kwargs(MISSING)), {
        "operation_id": key, "expected_version": 1, "expected_response_version": 1, "question_id": "file",
        "size_bytes": 128, "mime": "image/png", "filename": "private-filename.png"}, format="json",
        HTTP_IDEMPOTENCY_KEY=key)
    assert response_pair(real) == response_pair(absent) == (404, "not_found"), (real.data, absent.data)
    assert real.content == absent.content
    command = {"operation_id": key, "expected_version": 1, "generation": 1}
    for name, verb in (("member-event-stage-file-complete", "post"), ("member-event-stage-file-detail", "delete")):
        theirs = getattr(stranger, verb)(reverse(name, kwargs=kwargs(asset_id=completed_id)), command, format="json",
                                         HTTP_IDEMPOTENCY_KEY=key)
        gone = getattr(stranger, verb)(reverse(name, kwargs=kwargs(MISSING, asset_id=completed_id)), command, format="json",
                                       HTTP_IDEMPOTENCY_KEY=key)
        assert response_pair(theirs) == response_pair(gone) == (404, "not_found"), (name, theirs.data, gone.data)
        assert theirs.content == gone.content
    assert sorted(StageFormAsset.objects.values_list("pk", "state", "version")) == before
    key = str(uuid4())
    done = owner.post(reverse("member-event-stage-file-complete", kwargs=kwargs(asset_id=completed_id)),
                      {**command, "operation_id": key}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert response_pair(done) == (202, None), done.data
    key = str(uuid4())
    removed = owner.delete(reverse("member-event-stage-file-detail", kwargs=kwargs(asset_id=kept_id)),
                           {"operation_id": key, "expected_version": 1}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert response_pair(removed) == (200, None), removed.data
