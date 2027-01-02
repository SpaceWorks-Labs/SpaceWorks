"""Versioned submissions, team operations and programme definitions."""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.adapters.d07_sweep_batch06_events import new_event
from tests.census.adapters.d07_sweep_batch16_programme import participant_team, programme
from tests.census.adapters.d07_sweep_batch17_judging import project_world

ADMIN = "events-programme-admin-"
PUBLISH = (ADMIN + "submission-stage-shortlist-publish", "POST")
BULK = (ADMIN + "submission-stage-triage", "POST")
AMEND = (ADMIN + "submissions-amend", "POST")
REINSTATE = (ADMIN + "submissions-reinstate", "POST")
TRIAGE = (ADMIN + "submissions-triage", "POST")
INTEGRITY = (ADMIN + "submissions-integrity-list", "GET")
MOVE = (ADMIN + "team-move-member", "POST")
RESTORE = (ADMIN + "team-restore", "POST")
EXPORT = (ADMIN + "teams-export", "GET")  # 1290 sweep: check the private export against a real roster; backend/apps/events/mentoring/import_export.py:48-75
PREVIEW = (ADMIN + "teams-import-preview", "POST")
COMMIT = (ADMIN + "teams-import-commit", "POST")
TRACK = (ADMIN + "tracks-list", "POST")
POSTING = (ADMIN + "volunteer-postings-list", "POST")
SUBMISSIONS = {PUBLISH, BULK, AMEND, REINSTATE, TRIAGE, INTEGRITY}
TEAMS = {MOVE, RESTORE, EXPORT, PREVIEW, COMMIT}
CASES = SUBMISSIONS | TEAMS | {TRACK, POSTING}
REASON = "D07 reviewed submission"
TITLE = "D07 revised workshop project"
FLAG = "github_commit_before_kickoff"


def submission_control(case, world, op):
    # 1290 sweep: bind the real stage and current submission or shortlist revision; backend/apps/events/submissions/stage_shortlists.py:119-145 and moderation.py:8-55
    from apps.events.submissions.integrity import record_flag_locked
    from apps.events.submissions.moderation import triage
    from apps.events.submissions.ports import boundary
    from tests.census.adapters.d02_family_c import published_world

    project = project_world(world)
    event, row, stage = (project.objects[key] for key in ("event", "submission", "stage"))
    if case == PUBLISH:
        published_world(project, op, world.actor)
        shortlist = project.objects["shortlist"]
        return {"pk": event.pk, "stage_id": shortlist.stage_id}, {
            "operation_id": str(uuid4()), "shortlist_id": shortlist.pk,
        }, (shortlist, row)
    if case == BULK:
        return {"pk": event.pk, "stage_id": stage.pk}, {
            "operation_id": str(uuid4()), "submission_ids": [row.pk], "triage": "eligible", "reason": REASON,
        }, stage
    if case == INTEGRITY:
        # 1290 sweep: record an informational flag on the sealed snapshot through its writer; backend/apps/events/submissions/integrity.py:52-61 and views_integrity.py:64-73
        with boundary().locked(actor=world.actor, event_id=event.pk, team_id=None, action="triage"):
            record_flag_locked(actor=world.actor, event=event, snapshot=row.current_snapshot,
                               evidence={"rule_key": FLAG, "commit_sha": "a" * 40})
        return {"pk": event.pk}, None, row
    values = {"reason": REASON}
    if case == REINSTATE:
        triage(actor=world.actor, event_id=event.pk, submission_id=row.pk, operation_id=str(uuid4()),
               expected_version=row.version, triage="ineligible", reason=REASON)
        row.refresh_from_db()
    elif case == AMEND:
        values["patch"] = {"title": TITLE}
    else:
        values["triage"] = "eligible"
    return {"pk": event.pk, "submission_id": row.pk}, envelope(row.version, **values), row


def import_commit(team, actor):
    # 1290 sweep: obtain the actor's own preview receipt and its current mapping digest; backend/apps/events/mentoring/import_workflow.py:12-45
    from apps.events.mentoring.import_workflow import preview

    row = preview(actor=actor, event_id=team.event_id, payload=import_payload(team)).row
    return envelope(row.version, preview_token=str(row.token), mapping_sha256=row.mapping_sha256), row


def import_payload(team):
    return envelope(rows=[{"team_id": team.pk, "member_ids": [team.leader_id], "alias": team.name}])


def team_control(case, world):
    # 1290 sweep: move between two admitted rosters, restore a real soft deletion, or use an explicit team import; backend/apps/events/hackathons/team_moderation.py:88-181 and backend/apps/events/contributions/team_access.py:50-77
    from apps.events.hackathons.team_moderation import delete

    event, config = programme(world)
    team = participant_team(world, event, config)
    bindings = {"pk": event.pk}
    if case == EXPORT:
        return bindings, None, team
    if case == PREVIEW:
        return bindings, import_payload(team), team
    if case == COMMIT:
        body, preview = import_commit(team, world.actor)
        return bindings, body, (team, preview)
    if case == RESTORE:
        team = delete(event_id=event.pk, team_id=team.pk, actor=world.actor, data=envelope(team.version))
        body = envelope(team.version)
    else:
        target = participant_team(world, event, config, name="D07 destination team")
        team.refresh_from_db()
        body = envelope(team.version, member_id=team.leader_id, to_team_id=target.pk)
    return {**bindings, "team_id": team.pk}, body, team


def control(case, world, op):
    if case in SUBMISSIONS:
        return submission_control(case, world, op)
    if case in TEAMS:
        return team_control(case, world)
    # 1290 sweep: submit a version-zero definition and an open posting with a valid application window; backend/apps/events/judging/definitions_workflow.py:15-61 and backend/apps/events/contributions/views_admin.py:82-87
    from django.utils import timezone

    if case == TRACK:
        event, _ = programme(world)
        body = envelope(name="D07 workshop track")
    else:
        event = new_event(world, publish=True)
        body = envelope(role="volunteer", title="D07 workshop shift", state="open",
                        opens_at=(timezone.now() - timedelta(hours=1)).isoformat(),
                        closes_at=event.starts_at.isoformat())
    return {"pk": event.pk}, body, event


def assert_control(case, response, witness):
    # 1290 sweep: check addressed rows, resulting revisions and the exact selected snapshot or mapping; backend/apps/events/submissions/stage_shortlists.py:157-174, stage_staff.py:62-73 and backend/apps/events/mentoring/views_operations.py:157-161
    if case == EXPORT:
        # 1290 sweep: assert only the documented CSV columns and this team's admitted roster; backend/apps/events/mentoring/import_export.py:22-28,57-64
        from csv import reader
        from io import StringIO

        assert list(reader(StringIO(response.content.decode("utf-8-sig")))) == [
            ["team_id", "member_ids", "alias"], [str(witness.pk), str(witness.leader_id), witness.name]]
        return
    data = response.data
    if case == PUBLISH:
        shortlist, row = witness
        assert (data["stage_id"], data["current"]["id"]) == (shortlist.stage_id, shortlist.pk)
        assert data["current"]["published_at"] is not None
        entry, = data["current"]["entries"]
        assert (entry["submission_id"], entry["snapshot_id"]) == (row.pk, row.current_snapshot_id)
    elif case == BULK:
        assert data == {"stage_id": witness.pk, "updated": 1, "triage": "eligible"}
    elif case == INTEGRITY:
        assert data == {"results": [{"submission_id": witness.pk, "snapshot_id": witness.current_snapshot_id,
                                      "rule_keys": [FLAG]}]}
    elif case in SUBMISSIONS:
        assert (data["id"], data["event_id"], data["version"]) == (
            witness.pk, witness.event_id, witness.version + 1)
        if case == AMEND:
            assert data["state"] == "locked" and data["snapshot_id"] is not None
            assert data["snapshot_id"] != witness.current_snapshot_id
        else:
            assert (data["snapshot_id"], data["triage"]) == (witness.current_snapshot_id, "eligible")
            if case == REINSTATE:
                assert (data["restored_assignments"], data["skipped_assignments"]) == (0, 0)
    elif case in {MOVE, RESTORE}:
        assert (data["id"], data["event_id"], data["version"], data["state"], data["member_count"]) == (
            witness.pk, witness.event_id, witness.version + 1,
            "disbanded" if case == MOVE else "forming", 0 if case == MOVE else 1)
    elif case == COMMIT:
        team, preview = witness
        assert (data["id"], data["event_id"], data["version"], data["state"], data["mapping_count"]) == (
            preview.pk, team.event_id, preview.version + 1, "committed", 1)
        assert data["mapping_sha256"] == preview.mapping_sha256
    elif case == PREVIEW:
        assert (data["event_id"], data["version"], data["state"], data["mapping_count"]) == (
            witness.event_id, 1, "preview", 1)
        assert data["preview_token"] and data["mapping_sha256"]
    else:
        assert data["id"] > 0 and (data["event_id"], data["version"]) == (witness.pk, 1)
        if case == POSTING:
            assert (data["title"], data["role"], data["state"]) == ("D07 workshop shift", "volunteer", "open")
