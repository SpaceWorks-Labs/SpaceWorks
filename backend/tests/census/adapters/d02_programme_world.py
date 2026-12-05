"""Hackathon programme prerequisites for the shared D02 world (round 6).

Run-5 clusters: 26 parameters 404 ``No HackathonConfig matches`` (admission_
transactions.py:53 requires an ENABLED config), 50 rejected by the deferred
``events_programme_team_leader_guard`` (0044_events_programme_guards.py:1375: a
live team must hold its leader as an ACTIVE member in the same transaction), and
32 ``team_id needs one proven model``. The field-only D07 sampler cannot know
that a team and its leader's membership are one atomic fact, so this seed builds
the one valid programme state the product's own guards accept, with the shared
person (decision 576: one generic world, never per-route hand code). Every model
save, check constraint and trigger still runs; nothing is patched.
"""
from django.db import connection, transaction
from django.utils import timezone


def seed_programme(world_objects, event, actor, registration, *, participant=True, workflow=False):
    from apps.events.hackathons.admission_models import HackathonApplication, HackathonConfig
    from apps.events.hackathons.team_models import HackathonTeam, HackathonTeamMember

    now = timezone.now()
    config = HackathonConfig.objects.filter(event=event).first()
    if config is None and workflow:
        from apps.events.hackathons.admission_config import update
        from tests.census.adapters.d02_workflow_worlds import envelope
        config = update(event_id=event.pk, actor=actor, data=envelope(enabled=True,
            attendance_required=False, review_mode="auto", finder_enabled=True,
            coc_body="D02 participants respect people, safety and shared equipment."))
    elif config is None:
        # Preserve the shared D07 constructor's initial-config contract: it owns
        # its submission-stage creation, so do not create that stage here too.
        config = HackathonConfig.objects.create(event=event, enabled=True, attendance_required=False)
    world_objects["hackathon_config"] = config
    if not participant:
        return world_objects
    # The application/team identity triggers (0044:1357-1372) bind member, event
    # and registration; the shared person's own registration satisfies all three.
    # One registration holds ONE application (unique registration_id), so a second seed for the same
    # person and event (D02 dispatch, then D07 programme_rows; or an admission world whose applicant is
    # this actor) reuses the application and any active team membership instead of inserting again.
    # ha_event_member_unique is (event, member): an admission world may already hold this person's
    # application under a different registration row, so look it up by that key as well.
    application = (HackathonApplication.objects.filter(registration=registration).first()
                   or HackathonApplication.objects.filter(event=event, member=actor).first())
    if application is None:
        application = HackathonApplication.objects.create(
            event=event, member=actor, registration=registration, state="confirmed", submitted_at=now,
            coc_revision=config.coc_revision, coc_accepted_at=now,
            answer_event_date_revision=event.event_date_revision)
    member = HackathonTeamMember.objects.filter(application=application, state="active").first()
    if member is not None:
        team = member.team
    else:
        with transaction.atomic():
            team = HackathonTeam.objects.create(event=event, leader=actor, name="D02 census team",
                                                normalized_name="d02 census team")
            HackathonTeamMember.objects.create(event=event, team=team, application=application, member=actor,
                                               creator=actor, state="active", joined_at=now)
            # Fail here, at construction, if the deferred leader guard disagrees.
            with connection.cursor() as cursor:
                cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
                cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    world_objects.update({"hackathon_config": config, "hackathon_application": application,
                          "hackathon_team": team, "team": team, "application": application,
                          "team_member": team.memberships.get(member=actor)})
    if not workflow:
        # D07's public constructor expects these two rows in its return mapping.
        from types import SimpleNamespace
        from tests.census.adapters.d02_workflow_worlds import staged
        world_objects["event"] = event
        staged(SimpleNamespace(objects=world_objects, actor=actor))
    return world_objects
