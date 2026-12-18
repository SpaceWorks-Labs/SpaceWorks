"""Approved mentors, distinct eligible teams, live claims and real visit leases."""
from django.utils import timezone

from tests.census.adapters.d02_workflow_worlds import envelope


def mentoring(operation, world):
    from apps.events.hackathons.admission_models import HackathonApplication
    from apps.events.hackathons.team_workflow import create as create_team
    from apps.events.contributions.management_workflow import save_role
    from apps.events.contributions.role_workflow import edit as role_edit, transition
    from apps.events.mentoring import configuration_workflow as config, help_workflow as help_flow
    from apps.events.mentoring import round_management, round_workflow, assignment_workflow
    from apps.events.mentoring.models_queue import MentorProfile, MentorTeamAssignment
    from tests.events.checkin_helpers import make_member, register

    event, actor = world.objects["event"], world.actor
    peer = make_member(world.space, "d02-mentoring-peer")
    member_asker = "/member/" in operation.path and ("views_help." in operation.view_key or "views_office_hours." in operation.view_key)
    if member_asker:
        mentor, team = peer, world.objects["team"]
    else:
        # Initial confirmed participation is a prerequisite; team creation itself
        # uses the real team writer and its leader-membership deferred constraint.
        registration = register(event, peer)
        config_row = world.objects["hackathon_config"]
        HackathonApplication.objects.create(event=event, member=peer, registration=registration,
            state="confirmed", submitted_at=timezone.now(), coc_revision=config_row.coc_revision,
            coc_accepted_at=timezone.now())
        team = create_team(event_id=event.pk, actor=peer, data=envelope(name="D02 mentee team"))
        mentor = actor
        world.objects.update(team=team, hackathon_team=team)
    role = save_role(actor=actor, event_id=event.pk, payload=envelope(member_id=mentor.pk, role="mentor")).row
    # The proposed mentor accepts the current code of conduct through the role's own edit/submit
    # (approval refuses a role whose consent_revision differs from the programme's).
    from tests.census.adapters.d02_contribution_world import role_payload
    role.refresh_from_db()
    role_edit(actor=mentor, event_id=event.pk, assignment_id=role.pk,
              payload=role_payload(event, role.version), submit=True)
    role.refresh_from_db()
    transition(actor=actor, event_id=event.pk, assignment_id=role.pk, payload=envelope(role.version), action="approve")
    role.refresh_from_db()
    profile = MentorProfile.objects.get(assignment=role)
    config.save_profile(actor=actor, event_id=event.pk, assignment_id=role.pk, payload=envelope(profile.version,
        availability=[{"starts_at": event.starts_at.isoformat(), "ends_at": event.ends_at.isoformat()}]))
    role.refresh_from_db()
    profile.refresh_from_db()
    world.objects.update(role=role, profile=profile)
    category = config.save_help_type(actor=actor, event_id=event.pk,
                                     payload=envelope(key="d02-help", label="D02 mentoring")).row
    world.objects.update(help_type=category, type=category)
    from tests.census.adapters.d02_office_hours_world import office_hours
    office_hours(operation, world, role=role, team=team)
    cls = getattr(operation.callback, "cls", None)
    action = getattr(cls, "action", "")
    if "RenewHelpView" in operation.view_key:
        action = "renew"
    if "help_id" in operation.path:
        asker = team.leader
        help_ = help_flow.create(actor=asker, event_id=event.pk, payload=envelope(
            team_id=team.pk, type_key=category.key, summary="D02 private help request")).row
        if action in {"release", "resolve", "reopen", "renew"}:
            help_flow.command(actor=actor, event_id=event.pk, help_id=help_.pk, action="assign",
                payload=envelope(help_.version, mentor_assignment_id=role.pk, reason="D02 assigned mentor"))
            help_.refresh_from_db()
        if action == "reopen":
            help_flow.command(actor=actor, event_id=event.pk, help_id=help_.pk, action="resolve",
                payload=envelope(help_.version, resolution_note="D02 resolved"))
            help_.refresh_from_db()
        world.objects["help"] = help_
    if "assignment_id" in operation.path and "mentor-assignments/" in operation.path:
        run = assignment_workflow.assign(actor=actor, event_id=event.pk, proposed=action != "end",
            payload=envelope(event.version, team_ids=[team.pk], mode="round_robin"))
        mapping = MentorTeamAssignment.objects.get(pk=run.row.decisions[0]["id"])
        world.objects["assignment"] = mapping
    if "round_id" in operation.path:
        round_ = round_management.save(actor=actor, event_id=event.pk, payload=envelope(
            index=1, key="d02-visit", label="D02 visits", opens_at=event.starts_at,
            closes_at=event.ends_at)).row
        if action != "open" and not operation.view_key.endswith(".RoundDetailView"):
            round_workflow.transition(actor=actor, event_id=event.pk, round_id=round_.pk,
                                      payload=envelope(round_.version), action="open")
            round_.refresh_from_db()
        world.objects["round"] = round_
        if action in {"heartbeat", "release", "submit"} and "team_id" in operation.path:
            lease = round_workflow.visit(actor=actor, event_id=event.pk, round_id=round_.pk, team_id=team.pk,
                                         payload=envelope(round_.version), action="claim").row
            world.objects["lease"] = lease
