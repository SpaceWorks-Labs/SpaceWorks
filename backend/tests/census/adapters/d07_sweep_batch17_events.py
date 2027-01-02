"""Registration, event insight and submission-stage controls."""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.adapters.d07_sweep_batch06_events import member, new_event
from tests.census.adapters.d07_sweep_batch15_events import register_guest
from tests.census.adapters.d07_sweep_batch17_judging import project_world


ROTATE = ("registrations-credential-rotate", "POST")
REACCEPT = ("registration-reaccept", "POST")
INSIGHTS = ("space-insights", "GET")
PLAN = ("submission-stages", "PUT")
EXTEND = ("submission-stage-extensions", "POST")
SHORTLIST = ("submission-stage-shortlist", "GET")
PROMOTE = ("submission-stage-shortlist-promote", "POST")
STAGES = {PLAN, EXTEND, SHORTLIST, PROMOTE}
CASES = {ROTATE, REACCEPT, INSIGHTS} | STAGES


def registrations(case, world):
    # 1290 sweep: rotate a live registration credential at the current event version, or reaccept a rejected registration with capacity; backend/apps/events/credentials/workflow.py:81-141 and backend/apps/events/services_registration_state.py:192-234
    from apps.events import services

    event = new_event(world, publish=True, approval=case == REACCEPT)
    if case == REACCEPT:
        row = services.register(event, member=member(world), actor=world.actor, staff_registration=True)
        row = services.reject_registration(row, actor=world.actor)
        assert row.status == "rejected"
        return {"pk": event.pk, "registration_id": row.pk}, None, None, row

    from apps.events.credentials.workflow import current

    row = register_guest(world, event)
    previous = current(row)
    event.refresh_from_db()
    return {"pk": event.pk, "registration_id": row.pk}, envelope(event.version), None, (
        event, previous.generation + 1 if previous else 1)


def insights(world):
    # 1290 sweep: provide the required makerspace query and a cohort at the published privacy threshold; backend/apps/events/programme/views_insights.py:63-78 and analytics_org.py:52-75
    from apps.events.models import EventRegistration
    from apps.events.programme.analytics_org import K

    event = new_event(world, publish=True, running=True, capacity=K)
    for _ in range(K):
        person = member(world, "insight")
        EventRegistration.objects.create(event=event, member=person, name=person.username,
            email=person.email, phone=f"+9198{person.pk:08d}", status="attended")
    return {}, None, {"makerspace": world.space.pk}, (event, K)


def stages(case, world, op):
    # 1290 sweep: use the exact current plan fingerprint, a stage's actual team, and applied or published ranked shortlists; backend/apps/events/submissions/stage_service.py:26-58, stage_staff.py:26-49 and stage_promotion.py:37-107
    from apps.events.submissions import stage_service
    from apps.events.submissions.models_stages import SubmissionStage
    from tests.census.adapters.d02_family_c import _plan, published_world
    from tests.census.adapters.d02_family_k import promote_world

    project = project_world(world)
    rows = project.objects
    event, team, stage = rows["event"], rows["hackathon_team"], rows["stage"]
    bindings = {"pk": event.pk}
    if case == PLAN:
        fingerprint = stage_service.fingerprint(SubmissionStage.objects.filter(event=event).order_by("position"))
        body = {"operation_id": str(uuid4()), "expected_fingerprint": fingerprint, "stages": [{
            "id": stage.pk, "name": "D07 reviewed stage", "content_mode": stage.content_mode,
            "deadline": stage.deadline.isoformat(),
        }]}
        return bindings, body, None, stage
    if case == EXTEND:
        # 1290 sweep: extend past the stage cutoff without passing the event end; backend/apps/events/submissions/stage_staff.py:30-41
        _plan(project, [{"id": stage.pk, "name": stage.name, "content_mode": stage.content_mode,
                         "deadline": (event.ends_at - timedelta(minutes=30)).isoformat()}])
        until = event.ends_at - timedelta(minutes=5)
        body = {"operation_id": str(uuid4()), "team_id": team.pk, "until": until.isoformat(),
                "reason": "D07 reviewed team extension"}
        return {**bindings, "stage_id": stage.pk}, body, None, (stage, team, until)
    if case == SHORTLIST:
        published_world(project, op, world.actor)
        return {**bindings, "stage_id": rows["stage"].pk}, None, None, (rows["shortlist"], rows["snapshot"].pk)

    promote_world(project, op, world.actor)
    withdrawn, round_ = rows["d02k_withdrawn"], rows["judging_round"]
    stage = rows["stage"]
    current = stage.shortlists.get()
    replacement = round_.projects.exclude(snapshot_id=current.entries.get().snapshot_id).get()
    body = {"operation_id": str(uuid4()), "withdrawn_submission_id": withdrawn.pk}
    return {**bindings, "stage_id": stage.pk}, body, None, (current, replacement.snapshot_id)


def control(case, world, op):
    if case in STAGES:
        return stages(case, world, op)
    if case == INSIGHTS:
        return insights(world)
    return registrations(case, world)


def assert_control(case, data, witness):
    # 1290 sweep: assert the exact affected registration, aggregate, stage or shortlist entries; backend/apps/events/views_participation.py:140-151, programme/analytics_org.py:52-75 and submissions/stage_shortlists.py:157-174
    if case == ROTATE:
        event, generation = witness
        assert data["id"] > 0 and (data["event_id"], data["version"], data["credential_generation"]) == (
            event.pk, event.version + 1, generation)
    elif case == REACCEPT:
        assert data == {"id": witness.pk, "status": "registered", "payment_due": False}
    elif case == INSIGHTS:
        event, cohort = witness
        assert (data["k"], data["returning"]) == (
            cohort, {"suppressed": False, "attendees": cohort, "returning_percent": 0.0})
        assert [(row["event_id"], row["attended"]) for row in data["top_events"]] == [(event.pk, cohort)]
    elif case == PLAN:
        row, = data["stages"]
        assert (data["event_id"], row["id"], row["name"], row["version"]) == (
            witness.event_id, witness.pk, "D07 reviewed stage", witness.version + 1)
    elif case == EXTEND:
        stage, team, until = witness
        assert (data["stage_id"], data["team_id"], data["until"], data["reason"]) == (
            stage.pk, team.pk, until, "D07 reviewed team extension")
    else:
        shortlist, snapshot_id = witness
        current = data["current"]
        assert data["stage_id"] == shortlist.stage_id
        assert [row["snapshot_id"] for row in current["entries"]] == [snapshot_id]
        if case == PROMOTE:
            assert current["id"] != shortlist.pk
            assert (current["selection"], current["source_round_id"]) == ("promoted", shortlist.source_round_id)
            assert current["published_at"] is not None
        else:
            assert (current["id"], current["selection"], current["published_at"]) == (shortlist.pk, "manual", None)
