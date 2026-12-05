"""EVT-GAP-C2: the staff submission amend command by event state (published, cancelled, completed), exact effects (decision 1172).

Live proof of the same body: `test_submission_commands_cx11a_a4.py`. Amending reads the project, its stage and the version,
never `Event.status`, so a cancelled or completed event writes the same immutable second snapshot and audit row.
"""
from uuid import uuid4

import pytest
from django.apps import apps

from tests.events.route_support_cx11a_a4 import audit, exact, send
from tests.events.test_submission_commands_cx11a_a4 import A, M, submission_world
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STATES = ["published", "cancelled", "completed"]


@pytest.mark.parametrize("status", STATES)
def test_staff_amend_writes_the_corrected_snapshot_in_every_event_state(status):
    space, staff, _foreign, rows = submission_world(False)
    event, project = rows["event"], rows["submission"]
    member = member_client(rows["membership"].user, False)
    kwargs = {"makerspace_id": space.pk, "pk": event.pk, "team_id": rows["team"].pk}
    save = {"operation_id": str(uuid4()), "expected_version": project.version, "title": "EVTC2 project",
            "ai_declaration": {"used": False, "details": ""}, "reuse_declaration": {"used": False, "details": ""}}
    exact(send(member, M + "submission", kwargs, save, "patch"))
    project.refresh_from_db()
    submit = {"operation_id": str(uuid4()), "expected_version": project.version, "stage_id": rows["stage"].pk}
    first = exact(send(member, M + "submission-submit", kwargs, submit))
    event.status = status
    event.save(update_fields=["status"])
    snapshots = apps.get_model("events", "SubmissionSnapshot").objects.filter(submission=project)
    before = snapshots.count()
    body = {"operation_id": str(uuid4()), "expected_version": first["version"],
            "reason": "EVTC2 correct project title", "patch": {"title": "EVTC2 corrected project"}}
    amended = exact(send(staff, A + "amend", {"pk": event.pk, "submission_id": project.pk}, body))
    created = snapshots.get(pk=amended["snapshot_id"])
    assert (snapshots.count(), created.sequence, created.project["title"]) == (
        before + 1, snapshots.get(pk=first["snapshot_id"]).sequence + 1, "EVTC2 corrected project")
    assert snapshots.get(pk=first["snapshot_id"]).project["title"] == "EVTC2 project"
    project.refresh_from_db()
    assert (project.current_snapshot_id, project.version) == (created.pk, body["expected_version"] + 1)
    audit(space, "event.submission_amend", project)


@pytest.mark.parametrize("status", STATES)
def test_shortlist_promote_next_applies_in_every_event_state(status, monkeypatch):
    from datetime import timedelta
    from uuid import uuid4

    from django.utils import timezone

    from apps.events.submissions import stage_promotion
    from tests.events.judging_world_cx11a_a2 import extra_snapshot

    space, staff, _foreign, rows = submission_world(False)
    event, withdrawn = rows["event"], rows["submission"]
    other = extra_snapshot(rows).submission
    stage = apps.get_model("events", "SubmissionStage").objects.get(pk=rows["stage"].pk)
    stage.shortlist_after = True
    stage.deadline = timezone.now() - timedelta(hours=1)
    stage.save(update_fields=["shortlist_after", "deadline"])
    apps.get_model("events", "SubmissionStage").objects.create(event=event, position=2, name="EVTC2 final",
        deadline=event.ends_at, requires_previous=True)
    source = apps.get_model("events", "JudgingRound").objects.create(event=event, key="evtc2-source", mode="top3",
        state="finalized", submission_stage=stage)
    models = apps.get_model("events", "StageShortlist"), apps.get_model("events", "StageShortlistEntry")
    original = models[0].objects.create(event=event, stage=stage, fingerprint="f" * 64, selection="top_n",
        source_round=source)
    models[1].objects.create(shortlist=original, submission=withdrawn, snapshot=withdrawn.current_snapshot)
    apps.get_model("events", "StageShortlistAnnouncement").objects.create(event=event, shortlist=original,
        published_at=timezone.now())
    withdrawn.state = "withdrawn"
    withdrawn.save(update_fields=["state"])
    monkeypatch.setattr(stage_promotion, "_next_ranked", lambda current, keep: (
        [{"snapshot_id": other.current_snapshot_id, "rank": 2}], {other.current_snapshot_id: other}))
    event.status = status
    event.save(update_fields=["status"])
    body = {"operation_id": str(uuid4()), "withdrawn_submission_id": withdrawn.pk}
    result = exact(send(staff, "events-programme-admin-submission-stage-shortlist-promote",
                        {"pk": event.pk, "stage_id": stage.pk}, body))
    assert result["current"]["selection"] == "promoted"
    assert [row["submission_id"] for row in result["current"]["entries"]] == [other.pk]
    amendment = models[0].objects.get(pk=result["current"]["id"])
    assert (amendment.amends_id, amendment.created_by_id, amendment.entries.count()) == (
        original.pk, rows["role"].member_id, 1)
    assert amendment.announcement.published_by_id == rows["role"].member_id
    assert apps.get_model("audit", "AuditLog").objects.filter(
        makerspace=space, action="event.submission_stage.shortlist_promoted", target_id=str(amendment.pk)).count() == 1
