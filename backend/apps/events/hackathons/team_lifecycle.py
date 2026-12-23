"""Leaving, disbanding and eligibility repair preserve frozen roster history."""
from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from django.utils import timezone
from .admission_errors import check_version, fail
from .admission_ports import ports
from .admission_transactions import command, record, notice
from .team_models import HackathonTeam, HackathonTeamMember
from .team_workflow import require_forming, require_leader


def elect_leader_locked(team):
    active = team.memberships.filter(state="active")
    if not active.filter(member_id=team.leader_id).exists():
        survivor = active.order_by("joined_at", "pk").first()
        if survivor:
            team.leader_id = survivor.member_id
        else:
            team.state, team.seeking_members = "disbanded", False
    team.version += 1
    team.save()


def eligibility_changed_locked(ctx, application):
    from .team_models import HackathonFinderProfile
    finder = HackathonFinderProfile.objects.filter(event=ctx.event, member_id=application.member_id, opted_in=True).first()
    if finder and application.state not in ("offered", "confirmed"):
        finder.opted_in, finder.version = False, finder.version + 1
        finder.save()
        record(ctx, "finder_updated", finder, opted_in=False, version=finder.version)
    if application.state not in ("rejected", "declined", "expired", "withdrawn"):
        return
    membership = HackathonTeamMember.objects.filter(event=ctx.event, application=application, state="active").first()
    if membership is None:
        return
    team = HackathonTeam.objects.select_for_update().get(pk=membership.team_id)
    if team.state == "locked" or (ctx.config.team_lock_at and timezone.now() >= ctx.config.team_lock_at):
        team.eligibility_issue, team.version = True, team.version + 1
        team.save()
        record(ctx, "team_eligibility_flagged", team, application_id=application.pk)
    else:
        membership.state, membership.left_at = "removed", timezone.now()
        membership.save()
        elect_leader_locked(team)
        # An ended offer retains its sealed evidence. A later explicit reopen
        # invalidates that seal; membership edits never rewrite an accepted roster.
        record(ctx, "team_member_removed", membership, team_id=team.pk)
    for peer in team.memberships.filter(state="active").select_related("application"):
        notice(ctx, peer.application, "team_eligibility_changed")
    from .team_notifications import emit_team_locked
    emit_team_locked(team=team, kind="team_eligibility_changed")


MODERATION = "events.team_moderation"


def require_moderation(event):
    """Handover, removal and organiser moderation are one switch; off = 404 (decision 218)."""
    from apps.makerspaces.platform import feature_enabled
    if not feature_enabled(event.makerspace, MODERATION):
        fail("not_found", gettext("Not found."), status=404)


def cancel_member_registration_locked(ctx, member_id):
    """Leaving with `cancel_registration` also withdraws the member's application and place."""
    from .admission_lifecycle import cancel_registration_locked
    from .admission_models import HackathonApplication
    app = HackathonApplication.objects.select_related("registration").filter(
        event=ctx.event, member_id=member_id, registration__isnull=False).first()
    if app is None or app.state in ("withdrawn", "declined", "rejected", "expired"):
        return
    cancel_registration_locked(event=ctx.event, registration=app.registration, actor=ctx.actor, member_cancel=True,
                               locks=ctx.locks)


def leave(*, event_id, team_id, actor, data, cancel=False):
    with command(event_id=event_id, actor=actor, data=data, action=f"teams.{'cancel' if cancel else 'leave'}:{team_id}", owner=True,
                 gate=require_moderation if data.get("cancel_registration") and not cancel else None, capability_command="hackathons.team_lifecycle.leave") as ctx:
        team = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=team_id, event=ctx.event)
        if ctx.reference:
            # CENSUS-D02-9: the first command removed this standing; the receipt replays it.
            team._replay_summary = ctx.reference.get("payload")
            return team
        member = get_object_or_404(HackathonTeamMember, team=team, member=actor, state="active")
        if cancel:
            require_leader(team, actor)
        check_version(team, data["expected_version"])
        require_forming(ctx.config, team)
        if ports().has_submission(team_id=team.pk, event_id=ctx.event.pk):
            fail("active_submission", gettext("This team has a retained submission."))
        from .admission_cohorts import invalidate_locked
        invalidate_locked(ctx, team)
        selected = list(team.memberships.select_for_update().filter(state="active").order_by("pk")) if cancel else [member]
        notified = tuple(team.memberships.filter(state="active").values_list("member_id", flat=True))
        was_leader = team.leader_id == actor.pk
        for row in selected:
            row.state, row.left_at = "left", timezone.now()
            row.save()
            record(ctx, "team_member_left", row, team_id=team.pk)
        elect_leader_locked(team)
        if data.get("cancel_registration") and not cancel:
            require_moderation(ctx.event)
            cancel_member_registration_locked(ctx, actor.pk)
            record(ctx, "team_leave_cancelled_registration", team, member_id=actor.pk)
        if was_leader and not cancel and team.state != "disbanded":
            record(ctx, "team_leadership_transferred", team, new_leader_id=team.leader_id, reason_code="leader_left")
            from .team_notifications import emit_team_locked
            emit_team_locked(team=team, kind="team_leadership_transferred", member_ids=[team.leader_id])
        if team.state == "disbanded":
            for invite in team.invites.filter(revoked_at__isnull=True, redeemed_at__isnull=True):
                invite.revoked_at = timezone.now()
                invite.save(update_fields=["revoked_at"])
            record(ctx, "team_disbanded", team, reason_code=data.get("reason_code", "empty_team"))
        from .team_notifications import emit_team_locked
        emit_team_locked(team=team, kind="team_disbanded" if team.state == "disbanded" else "team_membership_updated", member_ids=notified)
        payload = {"id": team.pk, "event_id": team.event_id, "version": team.version,
                   "state": team.state, "allowed_actions": []}
        ctx.finish("team", team.pk, payload=payload)
        team._replay_summary = payload
        return team


def lock(*, event_id, team_id, actor, data):
    with command(event_id=event_id, actor=actor, data=data, action=f"teams.lock:{team_id}", owner=True, capability_command="hackathons.team_lifecycle.lock") as ctx:
        team = get_object_or_404(HackathonTeam.objects.select_for_update(), event=ctx.event, pk=team_id)
        require_leader(team, actor)
        if ctx.reference:
            return team
        check_version(team, data["expected_version"])
        cohort = getattr(team, "cohort", None)
        if ctx.config.team_mode == "team_together" and (cohort is None or cohort.state == "draft"):
            from .admission_cohorts import seal_locked
            seal_locked(ctx, team)
            team.version += 1
            team.save()
        else:
            from .team_workflow import lock_roster_locked
            lock_roster_locked(team_id=team.pk, locks=ctx.locks, actor=ctx.actor)
            team.refresh_from_db()
        ctx.finish("team", team.pk)
        return team


def transfer_leadership(*, event_id, team_id, actor, data):
    """The leader hands the team to another ACTIVE member; nobody outside the roster can lead."""
    with command(event_id=event_id, actor=actor, data=data, action=f"teams.handover:{team_id}", owner=True,
                 gate=require_moderation, capability_command="hackathons.team_lifecycle.transfer_leadership") as ctx:
        require_moderation(ctx.event)
        team = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=team_id, event=ctx.event)
        if ctx.reference:
            # The command boundary has re-checked the actor's current leadership before replay.
            return team
        require_leader(team, actor)
        check_version(team, data["expected_version"])
        if team.state == "disbanded":
            fail("not_found", gettext("Not found."), status=404)
        target = data["new_leader_id"]
        if target == actor.pk or not team.memberships.filter(state="active", member_id=target).exists():
            fail("invalid_leader", gettext("Choose another active member of this team."), status=400)
        team.leader_id, team.version = target, team.version + 1
        team.save()
        record(ctx, "team_leadership_transferred", team, new_leader_id=target, version=team.version)
        from .team_notifications import emit_team_locked
        emit_team_locked(team=team, kind="team_leadership_transferred", member_ids=[target])
        ctx.finish("team", team.pk)
        return team


def remove_member(*, event_id, team_id, actor, data):
    """The leader removes a member while the roster is open. The leader cannot be removed (hand over first)."""
    with command(event_id=event_id, actor=actor, data=data, action=f"teams.remove:{team_id}", owner=True,
                 gate=require_moderation, capability_command="hackathons.team_lifecycle.remove_member") as ctx:
        require_moderation(ctx.event)
        team = get_object_or_404(HackathonTeam.objects.select_for_update(), pk=team_id, event=ctx.event)
        require_leader(team, actor)
        if ctx.reference:
            return team
        check_version(team, data["expected_version"])
        require_forming(ctx.config, team)
        if data["member_id"] == team.leader_id:
            fail("leader_cannot_be_removed", gettext("Hand the team over first, or leave it."), status=400)
        row = get_object_or_404(HackathonTeamMember.objects.select_for_update(), team=team,
                                member_id=data["member_id"], state="active")
        from .admission_cohorts import invalidate_locked
        invalidate_locked(ctx, team)
        row.state, row.left_at = "removed", timezone.now()
        row.save()
        team.version += 1
        team.save()
        record(ctx, "team_member_removed", row, team_id=team.pk, by="leader")
        from .team_notifications import emit_team_locked
        emit_team_locked(team=team, kind="team_member_removed", member_ids=[row.member_id])
        ctx.finish("team", team.pk)
        return team
