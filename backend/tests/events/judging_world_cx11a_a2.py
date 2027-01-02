"""Real entitled judges and frozen projects for A2 route tests."""
from django.utils import timezone

from tests.events.checkin_helpers import make_member
from tests.events.programme.mentoring.helpers import led_team
from tests.events.route_helpers_cx11a_a2 import model


def judge_role(rows):
    event, actor, space = rows["event"], rows["role"].member, rows["space"]
    role = model("EventRoleAssignment").objects.create(event=event, makerspace=space,
        member=actor, role="judge", state="approved", approved_by=actor)
    grant = model("EventStaffGrant").objects.create(event=event, makerspace=space, user=actor,
        granted_by=actor, permissions=["judge"])
    model("EventGrantEntitlement").objects.create(event=event, makerspace=space,
        grant=grant, source_kind="role", role_assignment=role, permissions=["judge"], created_by=actor)
    return role


def extra_snapshot(rows):
    member = make_member(rows["space"], username="a2-second-project-owner")
    team = led_team(rows["event"], member, "A2 second team")
    submission = model("HackathonSubmission").objects.create(event=rows["event"], team=team,
        title="A2 second project", state="submitted", triage="eligible")
    snapshot = model("SubmissionSnapshot").objects.create(submission=submission, sequence=1,
        submitted_by=member, sealed_member_ids=[member.pk], content_sha256="c" * 64,
        project={"title": "A2 second project", "description": "Second real project", "public_requested": True})
    submission.current_snapshot = snapshot
    submission.save(update_fields=["current_snapshot"])
    return snapshot


def open_round(rows, mode="weighted_1_5"):
    round_ = rows["pairwise_round"] if mode == "pairwise" else rows["round"]
    round_.mode, round_.state = mode, "open"
    round_.configuration = {"mode": mode, "min_reviews": 3, "normalization": "none",
        "criteria_revision": 1, "criteria": [{"key": "quality", "label": "Quality", "weight": "1",
            "anchors": {str(n): str(n) for n in range(1, 6)}}], "settings": {"visibility": "all", "fresh_eyes": False}}
    if mode == "pairwise":
        from apps.events.judging.pairwise_ranking import DEFAULTS, PAIRWISE_VERSION
        round_.configuration["pairwise"] = {**DEFAULTS, "seed": "a2"}
        round_.algorithm_version = PAIRWISE_VERSION
    round_.visibility = "all"
    round_.save()
    model("JudgingRoundProject").objects.create(round=round_, snapshot=rows["snapshot"])
    return round_


def assignment(rows, round_, judge, snapshot=None, state="assigned"):
    return model("JudgeAssignment").objects.create(event=rows["event"], round=round_,
        judge_role_assignment=judge, submission_snapshot=snapshot or rows["snapshot"], state=state,
        batch="pairwise" if round_.mode == "pairwise" else "main")


def announced_result(rows):
    event, actor = rows["event"], rows["role"].member
    revision = model("EventResultRevision").objects.create(event=event, version=1,
        algorithm_version="a2", aggregates={}, content_sha256="b" * 64,
        created_by=actor, finalized_at=timezone.now())
    announcement = model("ResultAnnouncement").objects.create(event=event, result=revision,
        published_by=actor, published_at=timezone.now())
    model("ResultPublicationState").objects.create(event=event, current_announcement=announcement)
    return revision
