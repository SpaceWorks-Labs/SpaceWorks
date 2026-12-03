"""HTTP stage editor, extensions, triage and shortlist commands retain their audited writes."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.apps import apps
from django.utils import timezone

from tests.events.test_nested_switch_commands_cx11a import outsiders, request
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

# 506/625 (decision 1224): event-ID routes give a browser outsider the uniform surface_policy 403, identical for a missing id.
DENIED = (403, "permission_denied")

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons"])
def test_submission_stage_commands_gate_replays_and_restore_retained_shortlist(key, native):
    space, client, foreign, rows = world(native)
    event, actor, project = rows["event"], rows["role"].member, rows["submission"]
    stage = apps.get_model("events", "SubmissionStage").objects.create(event=event, position=1,
        name="Retained stage", deadline=event.ends_at - timedelta(minutes=30), shortlist_after=True)
    entry = apps.get_model("events", "SubmissionStageEntry").objects.create(submission=project, stage=stage,
        current_snapshot=rows["snapshot"], submitted_at=timezone.now(), triage="pending")
    apps.get_model("events", "SnapshotStage").objects.create(snapshot=rows["snapshot"], stage=stage)
    final_stage = apps.get_model("events", "SubmissionStage").objects.create(
        event=event, position=2, name="Final stage", deadline=event.ends_at, requires_previous=True)
    event_kwargs, stage_kwargs = {"pk": event.pk}, {"pk": event.pk, "stage_id": stage.pk}
    result = request(client, "submission-stages", event_kwargs, method="get")
    assert response_pair(result) == (200, None)
    edit = {"operation_id": str(uuid4()), "expected_fingerprint": result.data["fingerprint"],
        "stages": [{"id": stage.pk, "name": "Edited retained stage", "deadline": stage.deadline.isoformat(),
                    "shortlist_after": True},
                   {"id": final_stage.pk, "name": final_stage.name, "deadline": final_stage.deadline.isoformat(),
                    "requires_previous": True}]}
    extension = {"operation_id": str(uuid4()), "team_id": rows["team"].pk,
                 "until": (event.ends_at - timedelta(minutes=10)).isoformat(), "reason": "Staff extension"}
    triage = {"operation_id": str(uuid4()), "submission_ids": [project.pk],
              "triage": "eligible", "reason": "Staff reviewed the entry"}
    writes = [("submission-stages", event_kwargs, edit, "put"),
              ("submission-stage-extensions", stage_kwargs, extension, "post"),
              ("submission-stage-triage", stage_kwargs, triage, "post")]
    answers = {}
    for name, kwargs, body, method in writes:
        result = request(client, name, kwargs, body, method)
        assert response_pair(result) == (200, None)
        answers[name] = result.data
    stage.refresh_from_db()
    entry.refresh_from_db()
    project.refresh_from_db()
    assert (stage.name, stage.version) == ("Edited retained stage", 2)
    assert (entry.triage, entry.version, project.triage, project.version) == ("eligible", 2, "eligible", 2)
    assert list(apps.get_model("events", "StageExtension").objects.filter(stage=stage).values_list(
        "team_id", "created_by_id", "reason")) == [(rows["team"].pk, actor.pk, "Staff extension")]
    preview = {"selection": "manual", "submission_ids": [project.pk]}
    before_preview = domain_snapshot()
    result = request(client, "submission-stage-shortlist-preview", stage_kwargs, preview)
    assert response_pair(result) == (200, None)
    assert domain_snapshot() == before_preview
    assert [(r["submission_id"], r["snapshot_id"], r["team_id"]) for r in result.data["entries"]] == [
        (project.pk, rows["snapshot"].pk, rows["team"].pk)]
    apply = {**preview, "operation_id": str(uuid4()), "fingerprint": result.data["fingerprint"]}
    result = request(client, "submission-stage-shortlist-apply", stage_kwargs, apply)
    assert response_pair(result) == (200, None)
    writes.append(("submission-stage-shortlist-apply", stage_kwargs, apply, "post"))
    shortlist_id = result.data["current"]["id"]
    publish = {"operation_id": str(uuid4()), "shortlist_id": shortlist_id}
    result = request(client, "submission-stage-shortlist-publish", stage_kwargs, publish)
    assert response_pair(result) == (200, None)
    assert result.data["current"]["published_at"] is not None
    writes.append(("submission-stage-shortlist-publish", stage_kwargs, publish, "post"))
    assert list(apps.get_model("events", "StageShortlistEntry").objects.filter(shortlist_id=shortlist_id).values_list(
        "submission_id", "snapshot_id")) == [(project.pk, rows["snapshot"].pk)]
    assert apps.get_model("events", "StageShortlistAnnouncement").objects.filter(shortlist_id=shortlist_id,
        event=event, published_by=actor).count() == 1
    actions = ["event.submission_stages.updated", "event.submission_stage.extension_granted",
               "event.submission_triaged", "event.submission_stage.shortlist_applied", "event.submission_stage.shortlist_published"]
    logs = apps.get_model("audit", "AuditLog").objects.filter(makerspace=space, actor=actor, action__in=actions)
    assert list(logs.order_by("pk").values_list("action", flat=True)) == actions
    assert list(logs.filter(action="event.submission_triaged").values_list("target_id", "meta")) == [
        (str(project.pk), {"triage": "eligible", "version": 2, "stage_id": stage.pk})]
    # Submission receipts deliberately persist stable references, not full read projections.
    extension_id = apps.get_model("events", "StageExtension").objects.get(stage=stage).pk
    # The receipt allow-list also keeps the stable stage_id/updated references (boundary_adapter.py, 9bcdea0fb).
    expected_replays = [{"event_id": event.pk}, {"id": extension_id, "stage_id": stage.pk},
                        {"stage_id": stage.pk, "updated": 1, "triage": "eligible"},
                        {"stage_id": stage.pk, "allowed_actions": ["apply", "publish"]},
                        {"stage_id": stage.pk, "allowed_actions": []}]
    for (_, _, body, _), expected in zip(writes, expected_replays, strict=True):
        receipt = apps.get_model("events", "EventCommandReceipt").objects.get(event=event, actor=actor,
            operation_uuid=body["operation_id"])
        assert receipt.response_reference == expected
    before = domain_snapshot()
    probes = [*writes, ("submission-stage-shortlist-preview", stage_kwargs, preview, "post"),
              ("submission-stage-shortlist", stage_kwargs, {}, "get"),
              ("submission-stages", event_kwargs, {}, "get")]
    for name, kwargs, body, method in probes:
        outsiders(foreign, native, name, kwargs, body, method, browser=DENIED)
    assert domain_snapshot() == before
    field, original = disable(space, key)
    assert "events.applications" in space.enabled_features
    for name, kwargs, body, method in probes:
        for attempt in (body, {**body, "operation_id": str(uuid4())} if "operation_id" in body else body):
            with no_domain_writes():
                result = request(client, name, kwargs, attempt, method)
            assert response_pair(result) == (404, "not_found")
        outsiders(foreign, native, name, kwargs, body, method, browser=DENIED)
    assert domain_snapshot() == before
    restore(space, field, original)
    # Replays rebuild their answer: plan and shortlist from the live rows (stage_service.py:43, stage_shortlists.py:95/127),
    # the extension from its row (stage_staff.py:31); triage answers with its stored references (stage_staff.py:56).
    live_list = request(client, "submission-stage-shortlist", stage_kwargs, method="get").data
    rebuilt = {"submission-stages": request(client, "submission-stages", event_kwargs, method="get").data,
               "submission-stage-extensions": answers["submission-stage-extensions"],
               "submission-stage-shortlist-apply": live_list, "submission-stage-shortlist-publish": live_list}
    for (name, kwargs, body, method), expected in zip(writes, expected_replays, strict=True):
        result = request(client, name, kwargs, body, method)
        assert response_pair(result) == (200, None)
        assert result.data == rebuilt.get(name, expected)
    result = request(client, "submission-stage-shortlist", stage_kwargs, method="get")
    assert response_pair(result) == (200, None)
    assert result.data["current"]["id"] == shortlist_id
    assert result.data["current"]["published_at"] is not None
    assert domain_snapshot() == before
