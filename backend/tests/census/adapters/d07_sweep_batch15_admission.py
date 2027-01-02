"""Writer-built applications, decision batches and reviewer assignments."""
from datetime import timedelta

from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.adapters.d07_sweep_batch06_events import member, new_event


DECISIONS = "application-decisions-"
ASSIGN = "application-review-assign"
REVIEWS = "application-reviews"
STAGES = "application-stages"
PANEL = "application-stage-panel"
APPLY = "application-stage-assignment-apply"
PROGRESS = "application-stage-progress"
EXTEND = "applications-extend-rsvp"
RSVP = "applications-rsvp-on-behalf"
CASES = {
    *((DECISIONS + action, "POST") for action in ("cancel", "preview", "release", "stage")),
    (ASSIGN, "POST"), (REVIEWS, "GET"), (REVIEWS, "PATCH"), (STAGES, "GET"),
    (PANEL, "PUT"), (APPLY, "POST"), (PROGRESS, "GET"), (EXTEND, "POST"), (RSVP, "POST"),
}


def submitted(world, event, config):
    # 1290 sweep: submit an eligible local applicant through the registration bridge; backend/apps/events/hackathons/admission_workflow.py:94-145
    from apps.events.hackathons.admission_workflow import save_application

    application, _ = save_application(event=event, actor=member(world, "applicant"), submit=True,
        payload=envelope(form={}, answers={}, event_date_revision=event.event_date_revision,
                         coc={"revision": config.coc_revision, "accepted": True}))
    assert application.state == "submitted"
    return application


def assign_input(config, application, reviewer):
    return envelope(config.version, subjects=[{"application_id": application.pk}], reviewer_ids=[reviewer.pk])


def review_control(method, world, event, config, application, reviewer):
    # 1290 sweep: give the caller their own current assignment and every rubric score; backend/apps/events/hackathons/views_review.py:71-81 and review_workflow.py:34-39,103-128
    from apps.events.hackathons import review_workflow
    from apps.events.hackathons.review_models import ApplicationReviewAssignment

    assert review_workflow.assign(event_id=event.pk, actor=world.actor,
        data=assign_input(config, application, reviewer)) == {"missing_coverage": []}
    review = ApplicationReviewAssignment.objects.get(event=event, application=application, reviewer=reviewer)
    body = envelope(review.version, scores={"quality": 4}, notes="D07 review") if method == "PATCH" else None
    return {"pk": event.pk, "review_id": review.pk}, body, (review, application, config)


def for_reviewer(method, world, witness, reviewer):
    review, _, config = witness
    event = review.event
    return review_control(method, world, event, config, submitted(world, event, config), reviewer)


def stage_control(name, world, event, application):
    # 1290 sweep: publish a real stage subject and use its live panel fingerprint for apply; backend/apps/events/hackathons/views_stages.py:45-111 and admission_stage_assign.py:87-118
    from apps.events.hackathons import admission_stage_assign, admission_stages

    stage = admission_stages.create(event_id=event.pk, actor=world.actor,
                                    data=envelope(name="D07 review stage", reviews_per_application=1))
    if name == STAGES:
        return {}, None, stage
    bindings = {"stage_id": stage.pk}
    if name == PANEL:
        return bindings, envelope(stage.version, reviewer_ids=[world.actor.pk]), stage
    if name == PROGRESS:
        return bindings, None, application
    stage = admission_stages.set_panel(event_id=event.pk, stage_id=stage.pk, actor=world.actor,
                                      data=envelope(stage.version, reviewer_ids=[world.actor.pk]))
    plan = admission_stage_assign.preview(event=event, stage=stage, seed="d07-review", strategy="balanced")
    assert plan["pairs"] == [{"application_id": application.pk, "reviewer_id": world.actor.pk}]
    return bindings, envelope(stage.version, seed=plan["seed"], strategy=plan["strategy"],
                              fingerprint=plan["fingerprint"]), stage


def decision_control(name, world, event, application):
    # 1290 sweep: bind decision commands to a submitted application or a real draft batch and its version; backend/apps/events/hackathons/views_decisions.py:33-94 and admission_decisions.py:123-170
    from apps.events.hackathons import admission_decisions

    decisions = [{"application_id": application.pk, "expected_version": application.version, "outcome": "offer",
                  "reason_code": "reviewed", "review_override_code": "manager_reviewed"}]
    if name in {DECISIONS + "preview", DECISIONS + "stage"}:
        return {}, envelope(decisions=decisions), application
    batch = admission_decisions.stage(event_id=event.pk, actor=world.actor, data=envelope(decisions=decisions))
    if name in {DECISIONS + "cancel", DECISIONS + "release"}:
        return {}, envelope(batch.version, batch_id=batch.pk), batch
    admission_decisions.finish_batch(event_id=event.pk, actor=world.actor,
                                    data=envelope(batch.version, batch_id=batch.pk))
    application.refresh_from_db()
    assert application.state == "offered"
    if name == EXTEND:
        data = envelope(application.version, rsvp_due_at=(event.ends_at - timedelta(minutes=5)).isoformat(),
                        reason_code="staff_extension")
    else:
        data = envelope(application.version, decision="accept", reason_code="staff_confirmed")
    return {"application_id": application.pk}, data, application


def control(case, world):
    from apps.events.hackathons.admission_config import update

    # 1290 sweep: isolate each operation on an open application programme with a reviewed rubric; backend/apps/events/hackathons/admission_config.py:25-88
    name, method = case
    event = new_event(world, publish=True)
    config = update(event_id=event.pk, actor=world.actor, data=envelope(enabled=True, review_mode="rolling",
        review_count=1, rsvp_days=1, attendance_required=False,
        coc_body="Respect the people and equipment in the workshop.",
        review_rubric={"revision": 1, "criteria": [
            {"key": "quality", "label": "Quality", "anchors": {str(n): str(n) for n in range(1, 6)}}]}))
    application = submitted(world, event, config)
    if name == REVIEWS:
        bindings, body, witness = review_control(method, world, event, config, application, world.actor)
    elif name == ASSIGN:
        bindings, body, witness = {}, assign_input(config, application, world.actor), application
    elif name in {STAGES, PANEL, APPLY, PROGRESS}:
        bindings, body, witness = stage_control(name, world, event, application)
    else:
        bindings, body, witness = decision_control(name, world, event, application)
    return {"pk": event.pk, **bindings}, body, None, witness


def assert_control(case, data, witness):
    # 1290 sweep: match the specific versioned application, batch or stage in addition to its OpenAPI witness; backend/apps/events/hackathons/views_decisions.py:16-43 and views_stages.py:21-31,89-111
    name, method = case
    if name == DECISIONS + "preview":
        assert data["selection"]["selected"] == [witness.pk]
    elif name == DECISIONS + "stage":
        assert (data["event_id"], data["state"], [d["application_id"] for d in data["decisions"]]) == (
            witness.event_id, "draft", [witness.pk])
    elif name in {DECISIONS + "cancel", DECISIONS + "release"}:
        state = "cancelled" if name.endswith("cancel") else "committed"
        assert (data["id"], data["state"], data["version"]) == (witness.pk, state, witness.version + 1)
    elif name in {EXTEND, RSVP}:
        assert (data["id"], data["state"], data["version"]) == (
            witness.pk, "offered" if name == EXTEND else "confirmed", witness.version + 1)
    elif name == ASSIGN:
        assert data == {"missing_coverage": []}
    elif name == REVIEWS:
        row, application, config = witness
        assert (data["id"], data["state"], data["rubric"], [a["id"] for a in data["applications"]]) == (
            row.pk, "assigned" if method == "GET" else "submitted", config.review_rubric, [application.pk])
    elif name == STAGES:
        assert [stage["id"] for stage in data] == [witness.pk]
    elif name == PANEL:
        assert data["id"] == witness.pk and len(data["panel"]) == 1
    elif name == APPLY:
        assert (data["stage"]["id"], data["created"]) == (witness.pk, 1)
    else:
        assert [row["application_id"] for row in data] == [witness.pk]
