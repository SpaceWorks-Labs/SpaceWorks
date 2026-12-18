"""Applications, offers and review assignments made by the admitted command writers."""
from datetime import timedelta

from tests.census.adapters.d02_workflow_worlds import envelope


def admission(operation, world):
    owner, label = operation.view_key, operation.view_key.rsplit(".", 1)[-1]
    families = (".views_application.", ".views_decisions.", ".views_review.")
    if not any(part in owner for part in families):
        return
    from apps.events.hackathons import admission_config, admission_workflow, admission_decisions, review_workflow
    from apps.events.hackathons.admission_models import HackathonApplication
    from apps.events.hackathons.review_models import ApplicationReviewAssignment
    from tests.events.checkin_helpers import make_member

    event, config, actor = world.objects["event"], world.objects["hackathon_config"], world.actor
    config = admission_config.update(event_id=event.pk, actor=actor, data=envelope(config.version,
        review_mode="rolling", review_count=1, review_rubric={"revision": 1, "criteria": [
            {"key": "quality", "label": "Quality", "anchors": {str(n): str(n) for n in range(1, 6)}}]}))
    world.objects["hackathon_config"] = config
    person = actor if ".views_application." in owner else make_member(world.space, "d02-applicant")
    # A programme seed (D07 `programme_rows`) may already hold this person's application: save against ITS version (a first
    # save is version 0), and never re-save one that is past editing (the workflow refuses it); adopt it as it stands.
    held = HackathonApplication.objects.filter(event=event, member=person).first()
    data = envelope(held.version if held else 0, form={}, answers={}, event_date_revision=event.event_date_revision,
                    coc={"revision": config.coc_revision, "accepted": True})
    if held is not None and held.state not in {"draft", "submitted", "rejected", "declined", "expired", "withdrawn"}:
        application = held
    else:
        application, _status = admission_workflow.save_application(event=event, actor=person, payload=data,
            submit=label not in {"ApplicationView", "ApplicationSubmitView"})
    world.objects.update(application=application, hackathon_application=application)
    if application.registration_id:
        world.objects["registration"] = application.registration
    if label in {"DecisionCancelView", "DecisionReleaseView", "ApplicationRsvpView", "StaffRsvpView", "ExtendRsvpView"}:
        batch = admission_decisions.stage(event_id=event.pk, actor=actor, data=envelope(decisions=[{
            "application_id": application.pk, "expected_version": application.version, "outcome": "offer",
            "reason_code": "reviewed", "review_override_code": "manager_reviewed"}]))
        world.objects["batch"] = batch
        if label in {"ApplicationRsvpView", "StaffRsvpView", "ExtendRsvpView"}:
            admission_decisions.finish_batch(event_id=event.pk, actor=actor,
                data=envelope(batch.version, batch_id=batch.pk))
            application.refresh_from_db()
    if label == "ReviewView":
        review_workflow.assign(event_id=event.pk, actor=actor, data=envelope(config.version,
            subjects=[{"application_id": application.pk}], reviewer_ids=[actor.pk]))
        world.objects["review"] = ApplicationReviewAssignment.objects.get(event=event, application=application, reviewer=actor)


def values_for(operation, serializer, world, bindings):
    from apps.events.hackathons.admission_inputs import ApplicationInput
    from apps.events.hackathons.serializers_commands import (
        BatchInput, DateReviewInput, ExtendRsvpInput, ReviewAssignInput, ReviewInput, StageInput, TeamInput,
    )
    from apps.events.hackathons.serializers_config import ConfigInput
    config, event = world.objects["hackathon_config"], world.objects["event"]
    app, facts = world.objects.get("application"), {}
    if isinstance(serializer, (ConfigInput, ReviewAssignInput)):
        facts["expected_version"] = config.version
    if isinstance(serializer, ApplicationInput):
        facts.update(expected_version=app.version, form={}, answers={}, event_date_revision=event.event_date_revision,
                     coc={"revision": config.coc_revision, "accepted": True})
    if isinstance(serializer, StageInput):
        facts.update(expected_version=0, decisions=[{"application_id": app.pk, "expected_version": app.version,
            "outcome": "offer", "reason_code": "reviewed", "review_override_code": "manager_reviewed"}])
    if isinstance(serializer, BatchInput):
        facts.update(expected_version=world.objects["batch"].version, batch_id=world.objects["batch"].pk)
    if isinstance(serializer, ReviewAssignInput):
        facts.update(subjects=[{"application_id": app.pk}], reviewer_ids=[world.actor.pk])
    if isinstance(serializer, ReviewInput):
        facts.update(expected_version=world.objects["review"].version, scores={"quality": 4}, notes="D02 complete review")
    if isinstance(serializer, DateReviewInput):
        from zoneinfo import ZoneInfo
        facts.update(expected_version=app.version, confirmed=True, event_date_revision=event.event_date_revision,
                     as_of_date=event.starts_at.astimezone(ZoneInfo(event.timezone_name)).date().isoformat())
    if isinstance(serializer, ExtendRsvpInput):
        facts.update(expected_version=app.version, rsvp_due_at=(event.ends_at - timedelta(minutes=5)).isoformat())
    if isinstance(serializer, TeamInput) and "team_id" not in bindings:
        facts.update(expected_version=0, name="D02 new team")
    # Owner/staff RSVP and withdrawal version the application, not Event.
    if operation.view_key.rsplit(".", 1)[-1] in {"ApplicationRsvpView", "ApplicationWithdrawView", "StaffRsvpView"}:
        facts["expected_version"] = app.version
    return facts
