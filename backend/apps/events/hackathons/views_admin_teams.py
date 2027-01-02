"""Organizer team reads expose operational roster state, never member answers."""
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from apps.events import unit_scope
from . import team_moderation
from .api_base import AdminView, ProgrammeCommandThrottle, paginated
from .serializers_commands import TeamMoveInput, TeamRenameInput
from .admission_inputs import CommandInput
from .team_models import HackathonTeam
from apps.events.submissions.views_projects import ERRORS


class OrganizerTeamSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    event_id = serializers.IntegerField()
    version = serializers.IntegerField()
    name = serializers.CharField()
    state = serializers.CharField()
    member_count = serializers.IntegerField()
    eligibility_issue = serializers.BooleanField()
    roster_hash = serializers.CharField()
    allowed_actions = serializers.ListField(child=serializers.CharField())


class OrganizerTeamPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = OrganizerTeamSerializer(many=True)


def project(row, *, member_count=None):
    if member_count is None:
        member_count = row.memberships.filter(state="active").count()
    return {"id": row.pk, "event_id": row.event_id, "version": row.version,
        "name": row.name, "state": row.state, "member_count": member_count,
        "eligibility_issue": row.eligibility_issue, "roster_hash": row.roster_hash, "allowed_actions": []}


def _named(rows, params):
    """The team pickers search the whole event, not the page on screen."""
    term, state = (params.get("q") or "").strip()[:100], (params.get("state") or "").strip()[:32]
    if term:
        rows = rows.filter(name__icontains=term)
    return rows.filter(state=state) if state else rows


class OrganizerTeamListView(AdminView):
    permission = "manage_team"

    @extend_schema(summary="List event teams", tags=["Event programme teams"], responses={200: OrganizerTeamPageSerializer, **ERRORS},
                   parameters=[OpenApiParameter("q", str, description="Part of the team name."),
                               OpenApiParameter("state", str, description="Only teams in this state, such as `forming`.")])
    def get(self, request, pk):
        event, _ = self.team_admin_target(request, pk)
        rows = _named(HackathonTeam.objects.filter(event=event), request.query_params).annotate(
            active_member_count=Count("memberships", filter=Q(memberships__state="active")),
        ).order_by("pk")
        return paginated(request, rows, lambda row: project(row, member_count=row.active_member_count))


class OrganizerTeamMemberSerializer(serializers.Serializer):
    member_id = serializers.IntegerField()
    is_leader = serializers.BooleanField()
    display_name = serializers.CharField(allow_blank=True)


class OrganizerTeamDetailSerializer(OrganizerTeamSerializer):
    members = OrganizerTeamMemberSerializer(many=True)


def project_detail(row, *, actor=None):
    """E-F4: the active roster for "move member". Names come only from the member's own team profile."""
    from .team_projection import profile
    members = list(row.memberships.filter(state="active").order_by("joined_at", "pk"))
    shown = unit_scope.narrow(row.memberships.filter(state="active"), actor, row.event.makerspace_id, "member_id")
    shown = set(shown.values_list("member_id", flat=True))
    return {**project(row, member_count=len(members)), "members": [{"member_id": m.member_id, "is_leader": m.member_id == row.leader_id,
                                         "display_name": (profile(row.event_id, m.member_id) or {}).get("display_name", "")}
                                        for m in members if m.member_id in shown]}


class OrganizerTeamDetailView(AdminView):
    permission = "manage_team"

    @extend_schema(summary="Read an event team roster", tags=["Event programme teams"], responses={200: OrganizerTeamDetailSerializer, **ERRORS})
    def get(self, request, pk, team_id):
        event, _ = self.team_admin_target(request, pk)
        team = get_object_or_404(HackathonTeam.objects.select_related("event"), event=event, pk=team_id)
        return Response(project_detail(team, actor=request.user))


class OrganizerTeamCommandView(AdminView):
    permission = "manage_team"
    throttle_classes = [ProgrammeCommandThrottle]
    serializer = CommandInput
    service = None

    def post(self, request, pk, team_id):
        event, _ = self.team_admin_target(request, pk)
        data = self.command_data(request, self.serializer)
        if "member_id" in data:
            unit_scope.require(request.user, event.makerspace_id, data["member_id"])
        team = self.service(event_id=event.pk, team_id=team_id, actor=request.user, data=data)
        return Response(project(team))


class OrganizerTeamRenameView(OrganizerTeamCommandView):
    serializer = TeamRenameInput
    service = staticmethod(team_moderation.rename)

    @extend_schema(tags=["Event programme teams"], request=TeamRenameInput, responses={200: OrganizerTeamSerializer, **ERRORS},
                   summary="Organiser renames a team")
    def post(self, request, pk, team_id):
        return super().post(request, pk, team_id)


class OrganizerTeamMoveView(OrganizerTeamCommandView):
    serializer = TeamMoveInput
    service = staticmethod(team_moderation.move_member)

    @extend_schema(tags=["Event programme teams"], request=TeamMoveInput, responses={200: OrganizerTeamSerializer, **ERRORS},
                   summary="Organiser moves a member to another open team")
    def post(self, request, pk, team_id):
        return super().post(request, pk, team_id)


class OrganizerTeamDeleteView(OrganizerTeamCommandView):
    service = staticmethod(team_moderation.delete)

    @extend_schema(tags=["Event programme teams"], request=CommandInput, responses={200: OrganizerTeamSerializer, **ERRORS},
                   summary="Organiser deletes a team; it can be restored for five minutes")
    def post(self, request, pk, team_id):
        return super().post(request, pk, team_id)


class OrganizerTeamRestoreView(OrganizerTeamCommandView):
    service = staticmethod(team_moderation.restore)

    @extend_schema(tags=["Event programme teams"], request=CommandInput, responses={200: OrganizerTeamSerializer, **ERRORS},
                   summary="Undo a team delete inside the five-minute window")
    def post(self, request, pk, team_id):
        return super().post(request, pk, team_id)
