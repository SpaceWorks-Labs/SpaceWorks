from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import serializers
from rest_framework.response import Response
from apps.events import unit_scope
from apps.admin_api.permissions import IsActiveStaff
from apps.events.contributions.api_common import ProgrammeView, page_schema, paginated
from apps.events.contributions.serializers import CommandSerializer, ReasonCommandSerializer, ERRORS
from apps.events.contributions.ports import ports
from .models_queue import EventHelpRequest
from .help_facts import HelpFacts
from . import help_workflow, policy, projections
from .serializers import (HelpCreateSerializer, HelpSerializer, CommentInputSerializer, CommentSerializer,
                          ResolveInputSerializer, ReopenInputSerializer, AssignHelpSerializer)


def collection_standing(event, actor):
    """Private collections prove metadata standing before ProgrammeView's gates."""
    from apps.events import organizer_authority, series_authority
    from apps.events.models import EventRegistration
    from .views_member_topics import _participant
    if event.is_public:
        return
    if (EventRegistration.objects.filter(event=event, member=actor,
            status__in=("registered", "attended")).exists()
            or ports().teams.own_ids(actor_id=actor.pk, event_id=event.pk)
            or organizer_authority.can_manage_event(actor, event)
            or event.series_id and series_authority.can_manage_series(actor, event.series)):
        return
    _participant(event, actor)


# One component each: a second `page_schema` call would make a second class with the same name.
HELP_PAGE = page_schema("MemberHelpPage", HelpSerializer)
COMMENT_PAGE = page_schema("HelpCommentPage", CommentSerializer)


class HelpCollectionView(ProgrammeView):
    @extend_schema(summary="List my help requests", responses={200: HELP_PAGE, **ERRORS})
    def get(self, request, pk, makerspace_id=None):
        event = self.event(request, pk, makerspace_id,
            standing=lambda event: collection_standing(event, request.user))
        rows = EventHelpRequest.objects.filter(event=event, practice_run_id__isnull=True).select_related("type", "raised_by").order_by("-priority", "created_at", "pk")
        if not self.admin:
            ids = ports().teams.own_ids(actor_id=request.user.pk, event_id=pk)
            # A drop-in asker (no team) sees only the requests they raised themself.
            rows = rows.filter(Q(team_id__in=ids) | Q(team__isnull=True, raised_by=request.user))
        else:  # teamless askers are named, so a unit-limited organiser sees only their unit's
            allowed = unit_scope.allowed_ids(request.user, event.makerspace_id)
            if allowed is not None:
                rows = rows.filter(Q(team__isnull=False) | Q(raised_by_id__in=allowed))
        facts = HelpFacts(actor=request.user, event=event,
            team_ids={row.team_id for row in rows if row.team_id is not None})
        if self.admin and not facts.queue_manager:
            mentor = facts.mentor[0]
            ids = [row.pk for row in rows if row.claimed_by_id == mentor.pk
                   or (row.state == "open" and facts.eligible(row))]
            rows = rows.filter(pk__in=ids)
        return paginated(request, rows, lambda row: projections.help_request(row, actor=request.user,
            event=event, member=not self.admin, facts=facts))

    @extend_schema(summary="Ask a mentor for help", request=HelpCreateSerializer, responses={201: HelpSerializer, **ERRORS, 409: OpenApiResponse(
        ERRORS[409], description="Command conflict, including event_help_unavailable for a closed event.")})
    def post(self, request, pk, makerspace_id=None):
        # Staff authority and live switches precede even malformed input (517).
        # Members need the parsed team id to prove standing before the switches.
        event = self.event(request, pk) if self.admin else None
        if not self.admin:
            self.gate(request, pk, makerspace_id)  # no standing: 404 before the body (1204)
        payload = self.input(request, HelpCreateSerializer)
        def standing(event):
            team_id = payload.get("team_id")
            if team_id is not None:
                ports().teams.require_member(actor_id=request.user.pk, event_id=event.pk, team_id=team_id)
            else:
                from .help_workflow import attendee_standing
                attendee_standing(request.user, event)
        if event is None:
            event = self.event(request, pk, makerspace_id, standing=standing)
        result = help_workflow.create(actor=request.user, event_id=pk,
            payload=payload, mentor_origin=self.admin)
        return Response(projections.help_request(result.row, actor=request.user, event=event,
            member=not self.admin), status=result.status)


@extend_schema_view(get=extend_schema(summary="List the mentor help queue", responses={200: HELP_PAGE, **ERRORS}))
class AdminHelpCollectionView(HelpCollectionView):
    admin = True
    permission_classes = [IsActiveStaff]


class HelpTeamSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class AdminHelpTeamsView(ProgrammeView):
    admin = True
    permission_classes = [IsActiveStaff]
    http_method_names = ["get", "head", "options"]

    @extend_schema(summary="List the teams I may raise help for", responses={200: page_schema("MentorHelpTeamPage", HelpTeamSerializer), **ERRORS},
                   description="For a mentor of this event on shift; anyone else gets 404. Leaves out the mentor's own team, "
                               "teams they have a conflict with and teams outside their unit.")
    def get(self, request, pk):
        event = self.event(request, pk)
        return paginated(request, policy.raisable_teams(actor=request.user, event=event), dict)


def _asker_standing(actor, event, help_id):
    row = get_object_or_404(EventHelpRequest, pk=help_id, event=event)
    if row.team_id is None:
        get_object_or_404(EventHelpRequest, pk=row.pk, raised_by=actor)
    else:
        ports().teams.require_member(actor_id=actor.pk, event_id=event.pk, team_id=row.team_id)
    return row


def help_read(*, actor, event, help_id, project):
    """Decision 591(g): the asker's help request and comments (private text) are projected
    inside their own fresh read admission - the asker's or team member's live standing, the
    mentoring switch - never a command's revoked grant. Staff reads keep their authority."""
    from apps.events.services_write_boundary import read_boundary

    def standing(fresh):
        help_workflow._detail_access(actor, fresh, _asker_standing(actor, fresh, help_id), member_surface=True)
    with read_boundary(event, actor=actor, command="mentoring.views_help.help_read", revalidate=standing,
                       context={"read_subject": ("help_request", help_id, actor.pk)}):
        return project()


class HelpDetailView(ProgrammeView):
    def read(self, request, event, help_id, project):
        return project() if self.admin else help_read(actor=request.user, event=event, help_id=help_id, project=project)

    def target(self, request, pk, help_id, makerspace_id=None):
        def standing(event):
            _asker_standing(request.user, event, help_id)
        event = self.event(request, pk, makerspace_id, standing=standing)
        row = get_object_or_404(EventHelpRequest, pk=help_id, event=event)
        help_workflow._detail_access(request.user, event, row, member_surface=not self.admin)
        return event, row

    @extend_schema(summary="Read my help request", responses={200: HelpSerializer, **ERRORS})
    def get(self, request, pk, help_id, makerspace_id=None):
        event, row = self.target(request, pk, help_id, makerspace_id)
        return Response(self.read(request, event, help_id, lambda: projections.help_request(
            row, actor=request.user, event=event, detail=True, member=not self.admin)))


@extend_schema_view(get=extend_schema(summary="Read a help request", responses={200: HelpSerializer, **ERRORS}))
class AdminHelpDetailView(HelpDetailView):
    admin = True
    permission_classes = [IsActiveStaff]


class HelpCommentsView(HelpDetailView):
    @extend_schema(summary="List my help request comments", responses={200: COMMENT_PAGE, **ERRORS})
    def get(self, request, pk, help_id, makerspace_id=None):
        event, row = self.target(request, pk, help_id, makerspace_id)
        return self.read(request, event, help_id, lambda: paginated(
            request, row.comments.select_related("request").order_by("created_at", "pk"), projections.comment))

    @extend_schema(summary="Comment on my help request", request=CommentInputSerializer, responses={201: CommentSerializer, **ERRORS})
    def post(self, request, pk, help_id, makerspace_id=None):
        event, _ = self.target(request, pk, help_id, makerspace_id)
        result = help_workflow.comment(actor=request.user, event_id=pk, help_id=help_id,
            payload=self.input(request, CommentInputSerializer), member_surface=not self.admin)
        return Response(self.read(request, event, help_id, lambda: projections.comment(result.row)), status=result.status)


@extend_schema_view(get=extend_schema(summary="List help request comments", responses={200: COMMENT_PAGE, **ERRORS}),
                    post=extend_schema(summary="Add a help request comment", request=CommentInputSerializer, responses={201: CommentSerializer, **ERRORS}))
class AdminHelpCommentsView(HelpCommentsView):
    admin = True
    permission_classes = [IsActiveStaff]


class HelpCommandView(HelpDetailView):
    http_method_names = ["post", "options"]
    action = "cancel"
    serializer = CommandSerializer

    def execute(self, request, pk, help_id, makerspace_id=None):
        event = self.event(request, pk) if self.admin else self.target(request, pk, help_id, makerspace_id)[0]
        result = help_workflow.command(actor=request.user, event_id=pk, help_id=help_id,
            payload=self.input(request, self.serializer), action=self.action, member_surface=not self.admin)
        data = projections.help_request(result.row, actor=request.user, event=event, member=not self.admin)
        if self.action == "cancel":
            data["claim_released"] = True
        return Response(data)


class HelpCancelView(HelpCommandView):
    serializer = ReasonCommandSerializer

    @extend_schema(summary="Cancel my help request", request=ReasonCommandSerializer, responses={200: HelpSerializer, **ERRORS})
    def post(self, request, pk, help_id, makerspace_id):
        return self.execute(request, pk, help_id, makerspace_id)


class HelpReopenView(HelpCommandView):
    action = "reopen"
    serializer = ReopenInputSerializer

    @extend_schema(summary="Reopen my resolved help request", request=ReopenInputSerializer, responses={200: HelpSerializer, **ERRORS})
    def post(self, request, pk, help_id, makerspace_id=None):
        return self.execute(request, pk, help_id, makerspace_id)


class AdminHelpClaimView(HelpCommandView):
    admin = True
    action = "claim"
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Claim a help request", request=CommandSerializer, responses={200: HelpSerializer, **ERRORS})
    def post(self, request, pk, help_id):
        return self.execute(request, pk, help_id)


@extend_schema_view(post=extend_schema(summary="Release a help request claim", request=CommandSerializer, responses={200: HelpSerializer, **ERRORS}))
class AdminHelpReleaseView(AdminHelpClaimView):
    action = "release"


class AdminHelpResolveView(AdminHelpClaimView):
    action = "resolve"
    serializer = ResolveInputSerializer

    @extend_schema(summary="Resolve a help request", request=ResolveInputSerializer, responses={200: HelpSerializer, **ERRORS})
    def post(self, request, pk, help_id):
        return self.execute(request, pk, help_id)


@extend_schema_view(post=extend_schema(summary="Reopen a help request", request=ReopenInputSerializer, responses={200: HelpSerializer, **ERRORS}))
class AdminHelpReopenView(HelpReopenView):
    admin = True
    permission_classes = [IsActiveStaff]


class AdminHelpAssignView(AdminHelpClaimView):
    action = "assign"
    serializer = AssignHelpSerializer

    @extend_schema(summary="Assign a help request to a mentor", request=AssignHelpSerializer, responses={200: HelpSerializer, **ERRORS})
    def post(self, request, pk, help_id):
        return self.execute(request, pk, help_id)
