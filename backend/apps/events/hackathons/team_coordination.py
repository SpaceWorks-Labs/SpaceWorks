"""Private append-only comments and explicit finder opt-in."""
from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from .admission_errors import check_version, fail
from .admission_transactions import command, record
from .team_models import HackathonFinderProfile, TeamComment
from .team_projection import profile, require_own_team
from .team_workflow import member_application


def comment(*, event_id, team_id, actor, data):
    with command(event_id=event_id, actor=actor, data=data, action=f"teams.comment:{team_id}", owner=True, capability_command="hackathons.team_coordination.comment") as ctx:
        team = require_own_team(event_id=event_id, team_id=team_id, actor=actor)
        if ctx.reference:
            return get_object_or_404(TeamComment, pk=ctx.reference["id"], team=team)
        # A message changes nothing on the team, so it neither checks nor raises the team version: two people may post at
        # once, and a teammate editing the team keeps their draft. The operation id still stops a double post.
        if team.state == "disbanded":
            fail("team_closed", gettext("This team is closed."))
        row = TeamComment.objects.create(team=team, author=actor, encrypted_body=data["body"])
        record(ctx, "team_comment_added", row, team_id=team.pk, version=team.version)
        ctx.finish("team_comment", row.pk, status=201)
        return row


def comment_projector(actor):
    """Each message with who wrote it: the same member id and team-scope profile that the roster shows teammates."""
    profiles = {}

    def project(row):
        if row.author_id not in profiles:
            profiles[row.author_id] = profile(row.team.event_id, row.author_id)
        return {"id": row.pk, "team_id": row.team_id, "body": row.encrypted_body,
                "created_at": row.created_at, "team_version": row.team.version,
                "member_id": row.author_id, "is_mine": row.author_id == actor.pk, "profile": profiles[row.author_id]}
    return project


def comments_read(*, event_id, team_id, actor, project):
    """Decision 591(g): the private comment bodies are projected inside their own fresh
    read admission whose standing is the actor's ACTIVE membership of this team (the
    bodies are the team's, written by any member), never a command's revoked grant."""
    from apps.events.models import Event
    from apps.events.services_write_boundary import read_boundary
    from .admission_transactions import member_event
    from .api_base import require_hackathon

    def standing(fresh):
        member_event(actor, fresh.pk, fresh.makerspace_id)
        require_hackathon(fresh)
        require_own_team(event_id=fresh.pk, team_id=team_id, actor=actor)
    event = get_object_or_404(Event, pk=event_id)
    with read_boundary(event, actor=actor, command="hackathons.team_coordination.comments_read", revalidate=standing,
                       context={"read_subject": ("team_comments", team_id, actor.pk)}):
        return project()


def finder_profile(*, event_id, actor, data):
    with command(event_id=event_id, actor=actor, data=data, action="finder.edit", owner=True, capability_command="hackathons.team_coordination.finder_profile") as ctx:
        if not ctx.config.finder_enabled or ctx.config.team_mode != "individual_then_team":
            fail("not_found", gettext("Not found."), status=404)
        if data.get("opted_in") is not False:
            member_application(ctx, actor)
        row = HackathonFinderProfile.objects.select_for_update().filter(event=ctx.event, member=actor).first()
        if ctx.reference:
            return row
        check_version(row, data["expected_version"])
        row = row or HackathonFinderProfile(event=ctx.event, member=actor, version=0)
        for key in ("opted_in", "intro", "skills"):
            if key in data:
                setattr(row, key, data[key])
        row.version += 1
        row.save()
        record(ctx, "finder_updated", row, opted_in=row.opted_in, version=row.version)
        ctx.finish("finder_profile", row.pk)
        return row


def project_finder_profile(row, *, event_id):
    return {"id": row.pk if row else None, "event_id": event_id, "version": row.version if row else 0,
            "state": "visible" if row and row.opted_in else "hidden", "allowed_actions": ["edit"],
            "opted_in": bool(row and row.opted_in), "intro": row.intro if row else "", "skills": row.skills if row else []}
