"""Event, participant and contributed-role fixtures for the event role sweep."""
from tests.census.adapters.d02_workflow_worlds import envelope
from tests.census.adapters.d07_sweep_batch06_events import member, new_event


def programme(world, *, running=False):
    # 1290 sweep: open an event with a live hackathon and a code of conduct; backend/apps/events/hackathons/admission_config.py:25-88
    from apps.events.hackathons.admission_config import update

    event = new_event(world, publish=True, running=running)
    config = update(event_id=event.pk, actor=world.actor, data=envelope(
        enabled=True, attendance_required=False, team_min=1, review_mode="auto",
        coc_body="Respect the people and equipment in the workshop."))
    event.refresh_from_db()
    return event, config


def participant_team(world, event, config, *, name="D07 workshop team"):
    # 1290 sweep: confirm a local applicant and let them create their own eligible team; backend/apps/events/hackathons/admission_workflow.py:106-145, admission_rsvp.py:71-98 and team_workflow.py:64-79
    from apps.events.hackathons import admission_rsvp, admission_workflow, team_workflow

    leader = member(world, "team-lead")
    application, _ = admission_workflow.save_application(event=event, actor=leader, submit=True,
        payload=envelope(form={}, answers={}, event_date_revision=event.event_date_revision,
                         coc={"revision": config.coc_revision, "accepted": True}))
    assert application.state == "offered"
    confirmed = admission_rsvp.rsvp(event_id=event.pk, actor=leader,
                                    data=envelope(application.version, decision="accept"))
    assert confirmed.state == "confirmed"
    # 1290 sweep: give independently admitted teams distinct names for a move; backend/apps/events/hackathons/team_workflow.py:64-79
    return team_workflow.create(event_id=event.pk, actor=leader, data=envelope(name=name))


def approved_role(world, event, person, role_name):
    # 1290 sweep: use the assignee's current consent and the normal grant approval; backend/apps/events/contributions/management_workflow.py:148-184 and role_workflow.py:77-137
    from apps.events.contributions import management_workflow, role_workflow
    from tests.census.adapters.d02_contribution_world import role_payload

    assignment = management_workflow.save_role(actor=world.actor, event_id=event.pk,
        payload=envelope(member_id=person.pk, role=role_name)).row
    assignment = role_workflow.edit(actor=person, event_id=event.pk, assignment_id=assignment.pk,
        payload=role_payload(event, assignment.version), submit=True).row
    assignment = role_workflow.transition(actor=world.actor, event_id=event.pk, assignment_id=assignment.pk,
        payload=envelope(assignment.version), action="approve").row
    assert assignment.state == "approved"
    return assignment
