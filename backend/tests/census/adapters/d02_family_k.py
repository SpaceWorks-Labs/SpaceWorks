"""D02 round 12 family K: promoting the next ranked team onto a published stage shortlist (#180 S12).

Promotion needs, in order: a stage with a shortlist gate, TWO eligible live projects on it, a FINALIZED judging round bound
to that stage that ranks both (three scored reviews each, so ``finalists.ranked_rows`` - the product's own ranking - puts
project A first and project B second), a top-1 shortlist of A applied and published through ``stage_shortlists``, and A
withdrawn through the team's real ``withdraw`` command. Only the ranked inputs (assignments and scores) and the second team's
rows are inserted by hand, exactly as ``tests/events/test_shortlist_promote_cx11a_a4.py`` does; the ranking, the shortlist
and the withdrawal are the product writers.
"""
from uuid import uuid4

PROMOTE = "/api/v1/admin/events/<int:pk>/submission-stages/<int:stage_id>/shortlist/promote/"
BROADCAST_CREATE = "/api/v1/admin/events/<int:pk>/broadcasts/"


def _second_project(world, stage):
    from django.apps import apps
    from django.utils import timezone
    from apps.events.submissions.models_projects import HackathonSubmission
    from tests.events.checkin_helpers import make_member
    from tests.events.programme.mentoring.helpers import led_team

    event, first = world.objects["event"], world.objects["submission"]
    member = make_member(world.space, username="d02k-next-team")
    team = led_team(event, member, "D02 next ranked team")
    other = HackathonSubmission.objects.create(event=event, team=team, title="D02 next project", state="submitted",
                                               triage="eligible")
    frozen = type(first.current_snapshot).objects.create(submission=other, sequence=1, submitted_by=member,
        sealed_member_ids=[member.pk], project={"title": "D02 next project", "public_requested": True},
        content_sha256="b" * 64)
    other.current_snapshot = frozen
    other.save(update_fields=["current_snapshot"])
    entries = apps.get_model("events", "SubmissionStageEntry")
    for project, snapshot in ((first, first.current_snapshot), (other, frozen)):
        entries.objects.update_or_create(submission=project, stage=stage, defaults={
            "current_snapshot": snapshot, "submitted_at": timezone.now(), "triage": "eligible"})
        apps.get_model("events", "SnapshotStage").objects.get_or_create(snapshot=snapshot, stage=stage)
    return other, frozen


def _ranked_round(world, stage, snapshots):
    from django.apps import apps
    from django.utils import timezone
    from tests.accounts.account_factories import make_staff

    event, space, actor = world.objects["event"], world.space, world.actor
    round_ = apps.get_model("events", "JudgingRound").objects.create(event=event, key="d02k-ranked",
        mode="weighted_1_5", state="finalized", submission_stage=stage, normalization="none", min_reviews=3,
        configuration={"criteria": [{"key": "quality", "weight": "1"}], "min_reviews": 3, "normalization": "none"})
    for snapshot in snapshots:
        apps.get_model("events", "JudgingRoundProject").objects.create(round=round_, snapshot=snapshot)
    for index in range(3):
        judge = make_staff(space, username=f"d02k-judge-{index}", access_status="active")
        role = apps.get_model("events", "EventRoleAssignment").objects.create(event=event, makerspace=space,
            member=judge, role="judge", state="approved", approved_by=actor)
        grant = apps.get_model("events", "EventStaffGrant").objects.create(event=event, makerspace=space,
            user=judge, granted_by=actor, permissions=["judge"])
        apps.get_model("events", "EventGrantEntitlement").objects.create(event=event, makerspace=space,
            grant=grant, source_kind="role", role_assignment=role, permissions=["judge"], created_by=actor)
        for snapshot, score in zip(snapshots, (5, 3)):
            assignment = apps.get_model("events", "JudgeAssignment").objects.create(event=event, round=round_,
                judge_role_assignment=role, submission_snapshot=snapshot, state="scored")
            apps.get_model("events", "JudgeScore").objects.create(event=event, makerspace=space, assignment=assignment,
                criterion_values={"quality": score}, submitted_at=timezone.now())
    return round_


def promote_world(world, operation, actor):
    if "d02k_withdrawn" in world.objects:
        return
    from apps.events.submissions import stage_shortlists
    from apps.events.submissions.workflow import command
    from tests.census.adapters.d02_family_c import shortlist_world

    shortlist_world(world, operation, actor)
    event, stage, first = world.objects["event"], world.objects["stage"], world.objects["submission"]
    first.refresh_from_db()
    _, other_snapshot = _second_project(world, stage)
    round_ = _ranked_round(world, stage, [first.current_snapshot, other_snapshot])
    values = {"selection": "top_n", "source_round_id": round_.pk, "top_n": 1}
    plan = stage_shortlists.preview(actor=actor, event_id=event.pk, stage_id=stage.pk, values=values)
    assert [row["submission_id"] for row in plan["entries"]] == [first.pk], plan["entries"]
    applied = stage_shortlists.apply(actor=actor, event_id=event.pk, stage_id=stage.pk,
        values={**values, "operation_id": uuid4(), "fingerprint": plan["fingerprint"]})
    stage_shortlists.publish(actor=actor, event_id=event.pk, stage_id=stage.pk,
        values={"operation_id": uuid4(), "shortlist_id": applied["current"]["id"]})
    command(actor=first.team.leader, event_id=event.pk, team_id=first.team_id, operation_id=str(uuid4()),
            expected_version=first.version, action="withdraw")
    first.refresh_from_db()
    world.objects.update(d02k_withdrawn=first, judging_round=round_, round=round_)
    event.refresh_from_db()


def _values(world, operation, serializer, bindings):
    return {"withdrawn_submission_id": world.objects["d02k_withdrawn"].pk}


def no_open_draft(world, operation, actor):
    """Composer creation answers 201 only when the author has no open v2 draft (else it reopens it with 200 and no
    receipt), and the default programme seed makes one. Discard it through the product's own ``delete_draft``."""
    from apps.events.models_broadcasts import EventBroadcast
    from apps.events.programme.broadcast_draft import delete_draft, own_draft
    draft = own_draft(world.objects["event"], actor)
    if draft is not None:
        delete_draft(draft, actor)
    assert not EventBroadcast.objects.filter(event=world.objects["event"], created_by=actor, status="draft").exists()


HOOKS = {PROMOTE: promote_world, BROADCAST_CREATE: no_open_draft}
def _composer_values(world, operation, serializer, bindings):
    """Only version 2 (the composer) is keyed by Idempotency-Key and receipted; version 1 composes without either."""
    return {"render_schema_version": 2, "design": "classic", "ctas": []}


VALUES = {PROMOTE: _values, BROADCAST_CREATE: _composer_values}
