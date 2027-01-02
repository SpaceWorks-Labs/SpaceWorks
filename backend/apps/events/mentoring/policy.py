"""Live mentor eligibility. Display role labels and cached permission unions never suffice."""
from django.http import Http404
from django.utils.translation import gettext
from rest_framework.exceptions import APIException
from datetime import datetime
from django.apps import apps
from django.shortcuts import get_object_or_404
from django.utils import timezone
from apps.events import event_authority, unit_scope
from apps.events.contributions.commands import active_member
from apps.events.contributions.errors import ProgrammeError
from apps.events.contributions.models_roles import EventRoleAssignment
from apps.events.contributions.ports import ports
from .models_queue import MentorProfile, MentorTeamAssignment
from .models_rounds import MentorConflict


def in_windows(windows, at):
    for window in windows:
        start = datetime.fromisoformat(window["starts_at"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(window["ends_at"].replace("Z", "+00:00"))
        if start.tzinfo is not None and end.tzinfo is not None and start <= at < end:
            return True
    return False


def covers_interval(windows, start, end):
    for window in windows:
        window_start = datetime.fromisoformat(window["starts_at"].replace("Z", "+00:00"))
        window_end = datetime.fromisoformat(window["ends_at"].replace("Z", "+00:00"))
        if window_start.tzinfo is not None and window_end.tzinfo is not None and window_start <= start < end <= window_end:
            return True
    return False


def mentor_for(actor, event, *, at=None, assignment_id=None, on_shift=True):
    active_member(actor)
    rows = EventRoleAssignment.objects.filter(event=event, member=actor,
        role="mentor", state="approved", imported_inert=False)
    assignment = get_object_or_404(rows, **({"pk": assignment_id} if assignment_id is not None else {}))
    event_authority.require(actor, event, "mentor_queue")
    profile = get_object_or_404(MentorProfile, assignment=assignment, event=event)
    if on_shift and not in_windows(profile.availability or assignment.availability, at or timezone.now()):
        raise ProgrammeError("mentor_off_shift", gettext("You are outside your mentoring availability."), status=403)
    return assignment, profile


def visit_eligible(*, assignment, profile, team_id, skill_tags=(), at=None, priority_until=None, actor=None):
    now = at or timezone.now()
    ports().teams.require_eligible(event_id=assignment.event_id, team_id=team_id, at=now, actor=actor)
    members = ports().teams.member_ids(event_id=assignment.event_id, team_id=team_id)
    if assignment.member_id in members or MentorConflict.objects.filter(mentor=assignment,
        team_id=team_id, active=True, kind__in=["declared", "affiliation"]).exists():
        return False
    assigned = MentorTeamAssignment.objects.filter(event_id=assignment.event_id,
        mentor_assignment=assignment, team_id=team_id, state="active",
        active_from__lte=now, ended_at__isnull=True).exists()
    if assigned:
        return True
    has_assigned = MentorTeamAssignment.objects.filter(event_id=assignment.event_id,
        team_id=team_id, state="active", active_from__lte=now, ended_at__isnull=True).exists()
    if has_assigned and priority_until and now < priority_until:
        return False
    return not skill_tags or bool(set(profile.skills) & set(skill_tags))


def may_raise(*, actor, event, team_id):
    """A mentor limited to a unit only raises help for a team with someone of that unit in it."""
    allowed = unit_scope.allowed_ids(actor, event.makerspace_id)
    return allowed is None or bool(allowed & set(ports().teams.member_ids(event_id=event.pk, team_id=team_id)))


def raisable_teams(*, actor, event):
    """The teams a mentor may raise help for, by name, in a fixed number of queries.

    The same rule as `visit_eligible`: never their own team or one they have a conflict with. Whether each
    member still holds a confirmed place is checked for the one chosen team, when the request is sent.
    """
    assignment, _ = mentor_for(actor, event)
    HackathonTeam = apps.get_model("events", "HackathonTeam")
    rows = list(HackathonTeam.objects.filter(event=event, eligibility_issue=False).exclude(state="disbanded")
                .exclude(pk__in=MentorConflict.objects.filter(mentor=assignment, active=True,
                    kind__in=["declared", "affiliation"]).values("team_id"))
                .order_by("normalized_name", "pk").values("id", "name"))
    rosters = ports().teams.rosters(event_id=event.pk, team_ids=tuple(row["id"] for row in rows))
    allowed = unit_scope.allowed_ids(actor, event.makerspace_id)
    return [row for row in rows if actor.pk not in rosters[row["id"]]
            and (allowed is None or allowed & set(rosters[row["id"]]))]


def queue_manager(actor, event):
    return event_authority.can(actor, event, "manage_team") and event_authority.can(actor, event, "mentor_queue")


def require_queue_manager(actor, event):
    if not queue_manager(actor, event):
        raise ProgrammeError("queue_management_required", gettext("Queue management is required."), status=403)


def is_conflicted(*, member_id, team_id, round_id=None):
    """C conflict provider for D. A round override cannot weaken this predicate."""
    team = get_object_or_404(apps.get_model("events", "HackathonTeam"), pk=team_id)
    if member_id in ports().teams.member_ids(event_id=team.event_id, team_id=team_id):
        return True
    roles = EventRoleAssignment.objects.filter(event_id=team.event_id, member_id=member_id, role="mentor")
    return MentorConflict.objects.filter(mentor__in=roles, team_id=team_id, active=True).exists() or (
        MentorTeamAssignment.objects.filter(mentor_assignment__in=roles, team_id=team_id,
                                            state__in=["active", "ended"]).exists())


def conflicted_teams(*, member_ids, team_ids):
    """`is_conflicted` for many people and teams at once: the (member_id, team_id) pairs that are."""
    member_ids, team_ids = set(member_ids), set(team_ids)
    if not member_ids or not team_ids:
        return set()
    found = set(apps.get_model("events", "HackathonTeamMember").objects.filter(
        team_id__in=team_ids, member_id__in=member_ids, state="active").values_list("member_id", "team_id"))
    found |= set(MentorConflict.objects.filter(
        mentor__member_id__in=member_ids, mentor__role="mentor", team_id__in=team_ids, active=True,
    ).values_list("mentor__member_id", "team_id"))
    found |= set(MentorTeamAssignment.objects.filter(
        mentor_assignment__member_id__in=member_ids, mentor_assignment__role="mentor", team_id__in=team_ids,
        state__in=["active", "ended"]).values_list("mentor_assignment__member_id", "team_id"))
    return found


def drop_in_allowed(event):
    """Mentor help without a team (#128 C-36, E2-f): any event that is not a team hackathon.

    A hackathon here is what the programme context calls one: an enabled `HackathonConfig`
    while `events.hackathons` is on. Hackathons keep their team-only queue unchanged.
    """
    from apps.events.hackathons.admission_feature import hackathon_enabled
    from apps.events.hackathons.admission_models import HackathonConfig
    return not (hackathon_enabled(event.makerspace) and HackathonConfig.objects.filter(event=event, enabled=True).exists())


def request_eligible(*, assignment, profile, row, **kwargs):
    """`visit_eligible` for a team request; a drop-in only refuses the requester themself."""
    if row.team_id is None:
        if assignment.member_id == row.raised_by_id:
            return False
        tags = kwargs.get("skill_tags") or ()
        return not tags or bool(set(profile.skills) & set(tags))
    return visit_eligible(assignment=assignment, profile=profile, team_id=row.team_id, **kwargs)


def listed_eligible(**kwargs):
    """`request_eligible` for a list or a fan-out: a refusal about one team leaves that request out
    instead of failing everyone's. Claim, renew and assign still raise, so the mentor sees why."""
    try:
        return request_eligible(**kwargs)
    except Http404:
        return False
    except APIException as exc:
        if exc.status_code not in (403, 404, 409):
            raise
        return False


def request_alias(row, event):
    """What mentors see for the asker: the team's alias, or a drop-in's first name only."""
    if row.team_id is not None:
        return ports().teams.alias(event_id=event.pk, team_id=row.team_id)
    user = row.raised_by
    first = ((getattr(user, "first_name", "") or getattr(user, "display_name", "") or "").split(" ") or [""])[0]
    return f"{first or 'Attendee'} (drop-in)"
