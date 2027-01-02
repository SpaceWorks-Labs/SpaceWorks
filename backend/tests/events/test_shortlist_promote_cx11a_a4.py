"""A4 promotion uses real ranked scores, a preview fingerprint and immutable amendments."""
from uuid import uuid4

import pytest
from django.apps import apps
from django.utils import timezone

from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.events.programme.mentoring.helpers import led_team
from tests.events.route_support_cx11a_a4 import audit, event_outsider, exact, off_restore, send
from tests.events.test_submission_commands_cx11a_a4 import submission_world
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
P = "events-programme-admin-submission-stage-shortlist-"


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons"])
def test_shortlist_promote_retains_ranked_amendment_and_refuses_fresh_and_receipt_off(native, key):
    space, client, foreign, rows = submission_world(native)
    event, stage, actor, project, snapshot = [rows[k] for k in ("event", "stage", "role", "submission", "snapshot")]
    actor = actor.member
    type(stage).objects.filter(pk=stage.pk).update(shortlist_after=True)
    stage.refresh_from_db()
    member = make_member(space, username="a4-next-team")
    team = led_team(event, member, "A4 next ranked team")
    other = type(project).objects.create(event=event, team=team, title="A4 next project", state="submitted", triage="eligible")
    other_snapshot = type(snapshot).objects.create(submission=other, sequence=1, submitted_by=member,
        sealed_member_ids=[member.pk], project={"title": "A4 next project", "public_requested": True}, content_sha256="b" * 64)
    other.current_snapshot = other_snapshot
    other.save(update_fields=["current_snapshot"])
    for item, frozen in ((project, snapshot), (other, other_snapshot)):
        apps.get_model("events", "SubmissionStageEntry").objects.create(submission=item, stage=stage,
            current_snapshot=frozen, submitted_at=timezone.now(), triage="eligible")
        apps.get_model("events", "SnapshotStage").objects.create(snapshot=frozen, stage=stage)
    round_ = rows["round"]
    round_.mode, round_.state, round_.submission_stage = "weighted_1_5", "finalized", stage
    round_.configuration = {"criteria": [{"key": "quality", "weight": "1"}], "min_reviews": 3, "normalization": "none"}
    round_.save()
    for frozen in (snapshot, other_snapshot):
        apps.get_model("events", "JudgingRoundProject").objects.create(round=round_, snapshot=frozen)
    for i in range(3):
        judge = make_staff(space, username=f"a4-promotion-judge-{i}", access_status="active")
        role = apps.get_model("events", "EventRoleAssignment").objects.create(event=event, makerspace=space,
            member=judge, role="judge", state="approved", approved_by=actor)
        grant = apps.get_model("events", "EventStaffGrant").objects.create(event=event, makerspace=space,
            user=judge, granted_by=actor, permissions=["judge"])
        apps.get_model("events", "EventGrantEntitlement").objects.create(event=event, makerspace=space,
            grant=grant, source_kind="role", role_assignment=role, permissions=["judge"], created_by=actor)
        for frozen, score in ((snapshot, 5), (other_snapshot, 3)):
            assignment = apps.get_model("events", "JudgeAssignment").objects.create(event=event, round=round_,
                judge_role_assignment=role, submission_snapshot=frozen, state="scored")
            apps.get_model("events", "JudgeScore").objects.create(event=event, makerspace=space, assignment=assignment,
                criterion_values={"quality": score}, submitted_at=timezone.now())
    args = {"pk": event.pk, "stage_id": stage.pk}
    selection = {"selection": "top_n", "source_round_id": round_.pk, "top_n": 1}
    preview = exact(send(client, P + "preview", args, selection))
    assert [e["submission_id"] for e in preview["entries"]] == [project.pk]
    applied = exact(send(client, P + "apply", args,
        {**selection, "operation_id": str(uuid4()), "fingerprint": preview["fingerprint"]}))
    old_id = applied["current"]["id"]
    exact(send(client, P + "publish", args, {"operation_id": str(uuid4()), "shortlist_id": old_id}))
    participant = member_client(rows["membership"].user, native)
    exact(send(participant, "events-programme-member-teams-submission-withdraw",
        {"makerspace_id": space.pk, "pk": event.pk, "team_id": rows["team"].pk},
        {"operation_id": str(uuid4()), "expected_version": project.version}))
    promote = {"operation_id": str(uuid4()), "withdrawn_submission_id": project.pk}
    result = exact(send(client, P + "promote", args, promote))
    new_id = result["current"]["id"]
    shortlist = apps.get_model("events", "StageShortlist").objects.get(pk=new_id)
    assert (shortlist.selection, shortlist.amends_id, shortlist.source_round_id) == ("promoted", old_id, round_.pk)
    assert list(shortlist.entries.values_list("submission_id", "snapshot_id")) == [(other.pk, other_snapshot.pk)]
    assert apps.get_model("events", "StageShortlistAnnouncement").objects.get(shortlist=shortlist).published_by_id == actor.pk
    audit(space, "event.submission_stage.shortlist_promoted", shortlist)
    def restored():
        replay = exact(send(client, P + "promote", args, promote))
        assert replay == result  # the answer is rebuilt from the live shortlist, identical to the first call
        current = exact(send(client, "events-programme-admin-submission-stage-shortlist", args, method="get"))
        assert current["current"]["id"] == new_id
        audit(space, "event.submission_stage.shortlist_promoted", shortlist)
        assert apps.get_model("events", "StageShortlist").objects.get(pk=old_id).entries.get().submission_id == project.pk
    off_restore(space, key, [lambda fresh: send(client, P + "promote", args, promote, fresh=fresh)],
        outsider=lambda: event_outsider(foreign, native, P + "promote", args, promote), restored=restored)
