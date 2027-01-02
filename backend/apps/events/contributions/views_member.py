from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework.response import Response
from .api_common import ProgrammeView, paginated, page_schema
from .models_roles import EventRolePosting, EventRoleAssignment
from .models_shifts import EventShift, EventShiftSignup
from .ports import ports
from . import projections, role_workflow, shift_workflow, attendance_workflow
from .serializers import (RoleInputSerializer, RoleSerializer, PostingSerializer, SignupSerializer,
    ShiftSerializer, ShiftApplySerializer, CommandSerializer, DateReviewSerializer, ReasonCommandSerializer, ERRORS)


class PostingListView(ProgrammeView):
    feature = None

    @extend_schema(summary="List available contributor postings",
                   responses={200: page_schema("MemberRolePostingPage", PostingSerializer), **ERRORS})
    def get(self, request, pk, makerspace_id):
        self.event(request, pk, makerspace_id)
        ids = ports().visible_posting_ids(actor_id=request.user.pk, event_id=pk)
        rows = EventRolePosting.objects.filter(event_id=pk, pk__in=ids).order_by("pk")
        return paginated(request, rows, projections.posting)


class PostingDetailView(PostingListView):
    @extend_schema(summary="Read a contributor posting", responses={200: PostingSerializer, **ERRORS})
    def get(self, request, pk, makerspace_id, posting_id):
        self.event(request, pk, makerspace_id)
        ports().require_role_audience(actor_id=request.user.pk, event_id=pk, posting_id=posting_id)
        row = get_object_or_404(EventRolePosting, event_id=pk, pk=posting_id)
        return Response(projections.posting(row, actor=request.user, detail=True))


class RoleApplicationCreateView(PostingListView):
    http_method_names = ["post", "options"]
    @extend_schema(summary="Start a contributor application",
                   request=RoleInputSerializer, responses={201: RoleSerializer, **ERRORS})
    def post(self, request, pk, makerspace_id, posting_id):
        self.event(request, pk, makerspace_id)
        # No standing on the event and a non-public posting: the 404 an absent one is, before the body (decision 1204).
        # A public posting stays open to any active account, since events have no membership dependency.
        posting = get_object_or_404(EventRolePosting, pk=posting_id, event_id=pk)
        if posting.visibility != "public":
            self.gate(request, pk, makerspace_id)
        result = role_workflow.apply(actor=request.user, event_id=pk, posting_id=posting_id,
                                     payload=self.input(request, RoleInputSerializer))
        return Response(projections.owner_role(result.row, actor=request.user), status=result.status)


class RoleApplicationListView(PostingListView):
    @extend_schema(summary="List my contributor applications",
                   responses={200: page_schema("MemberRoleApplicationPage", RoleSerializer), **ERRORS})
    def get(self, request, pk, makerspace_id):
        event = self.event(request, pk, makerspace_id)
        from apps.makerspaces.platform import feature_enabled
        rows = EventRoleAssignment.objects.filter(event_id=pk, member=request.user).order_by("pk")
        for role in ("volunteer", "mentor"):
            if not feature_enabled(event.makerspace, role_workflow._feature(role)):
                rows = rows.exclude(role=role)
        return paginated(request, rows, lambda row: projections.role(row, owner=True))


class RoleApplicationDetailView(RoleApplicationListView):
    @extend_schema(summary="Read my contributor application", responses={200: RoleSerializer, **ERRORS})
    def get(self, request, pk, makerspace_id, assignment_id):
        self.event(request, pk, makerspace_id, standing=lambda event: get_object_or_404(
            EventRoleAssignment, event=event, pk=assignment_id, member=request.user))
        row = get_object_or_404(EventRoleAssignment, event_id=pk, pk=assignment_id, member=request.user)
        feature = role_workflow._feature(row.role)
        if feature:
            ports().require_event_feature(event_id=pk, feature=feature)
        return Response(projections.owner_role(row, actor=request.user))

    @extend_schema(summary="Edit my contributor application",
                   request=RoleInputSerializer, responses={200: RoleSerializer, **ERRORS})
    def patch(self, request, pk, makerspace_id, assignment_id):
        self.event(request, pk, makerspace_id, standing=lambda event: get_object_or_404(
            EventRoleAssignment, event=event, pk=assignment_id, member=request.user))
        result = role_workflow.edit(actor=request.user, event_id=pk, assignment_id=assignment_id,
                                    payload=self.input(request, RoleInputSerializer))
        return Response(projections.owner_role(result.row, actor=request.user), status=result.status)


class RoleSubmitView(RoleApplicationListView):
    http_method_names = ["post", "options"]
    @extend_schema(summary="Submit my contributor application",
                   request=RoleInputSerializer, responses={200: RoleSerializer, **ERRORS})
    def post(self, request, pk, makerspace_id, assignment_id):
        self.event(request, pk, makerspace_id, standing=lambda event: get_object_or_404(
            EventRoleAssignment, event=event, pk=assignment_id, member=request.user))
        result = role_workflow.edit(actor=request.user, event_id=pk, assignment_id=assignment_id,
            payload=self.input(request, RoleInputSerializer), submit=True)
        return Response(projections.owner_role(result.row, actor=request.user), status=result.status)


class RoleWithdrawView(RoleApplicationListView):
    http_method_names = ["post", "options"]
    @extend_schema(summary="Withdraw my contributor application",
                   request=ReasonCommandSerializer, responses={200: RoleSerializer, **ERRORS})
    def post(self, request, pk, makerspace_id, assignment_id):
        self.event(request, pk, makerspace_id, standing=lambda event: get_object_or_404(
            EventRoleAssignment, event=event, pk=assignment_id, member=request.user))
        result = role_workflow.transition(actor=request.user, event_id=pk, assignment_id=assignment_id,
            payload=self.input(request, ReasonCommandSerializer), action="withdraw")
        return Response(projections.role(result.row, owner=True))


class RoleDateReviewView(RoleApplicationListView):
    http_method_names = ["post", "options"]
    @extend_schema(summary="Confirm the revised event date",
                   request=DateReviewSerializer, responses={200: RoleSerializer, **ERRORS})
    def post(self, request, pk, makerspace_id, assignment_id):
        self.event(request, pk, makerspace_id, standing=lambda event: get_object_or_404(
            EventRoleAssignment, event=event, pk=assignment_id, member=request.user))
        result = role_workflow.transition(actor=request.user, event_id=pk, assignment_id=assignment_id,
            payload=self.input(request, DateReviewSerializer), action="date_review")
        return Response(projections.owner_role(result.row, actor=request.user))


class ShiftListView(ProgrammeView):
    feature = "events.volunteering"

    @extend_schema(summary="List volunteer shifts",
                   responses={200: page_schema("MemberVolunteerShiftPage", ShiftSerializer), **ERRORS})
    def get(self, request, pk, makerspace_id):
        self.event(request, pk, makerspace_id)
        ids = ports().visible_posting_ids(actor_id=request.user.pk, event_id=pk)
        rows = EventShift.objects.filter(event_id=pk, posting_id__in=ids, kind="volunteer").select_related("event").order_by("starts_at", "pk")
        return paginated(request, rows, lambda row: projections.shift(row, actor=request.user))


class ShiftApplyView(ShiftListView):
    http_method_names = ["post", "options"]
    @extend_schema(summary="Apply for a volunteer shift",
                   request=ShiftApplySerializer, responses={201: SignupSerializer, **ERRORS})
    def post(self, request, pk, makerspace_id, shift_id):
        self.gate(request, pk, makerspace_id)  # no standing: 404 before the body (1204)
        payload = self.input(request, ShiftApplySerializer)
        self.event(request, pk, makerspace_id, standing=lambda event: get_object_or_404(
            EventRoleAssignment, event=event, pk=payload["role_assignment_id"], member=request.user))
        result = shift_workflow.apply(actor=request.user, event_id=pk, shift_id=shift_id, payload=payload)
        return Response(projections.signup(result.row), status=result.status)


class SignupListView(ShiftListView):
    @extend_schema(summary="List my shift signups",
                   responses={200: page_schema("MemberShiftSignupPage", SignupSerializer), **ERRORS})
    def get(self, request, pk, makerspace_id):
        self.event(request, pk, makerspace_id)
        return paginated(request, EventShiftSignup.objects.filter(event_id=pk, member=request.user)
                         .select_related("shift", "event").order_by("pk"), projections.signup)


class SignupDetailView(SignupListView):
    @extend_schema(summary="Read my shift signup", responses={200: SignupSerializer, **ERRORS})
    def get(self, request, pk, makerspace_id, signup_id):
        self.event(request, pk, makerspace_id, standing=lambda event: get_object_or_404(
            EventShiftSignup, event=event, pk=signup_id, member=request.user))
        return Response(projections.signup(get_object_or_404(EventShiftSignup,
            event_id=pk, pk=signup_id, member=request.user)))


class SignupWithdrawView(SignupListView):
    http_method_names = ["post", "options"]
    @extend_schema(summary="Withdraw my shift signup",
                   request=CommandSerializer, responses={200: SignupSerializer, **ERRORS})
    def post(self, request, pk, makerspace_id, signup_id):
        self.event(request, pk, makerspace_id, standing=lambda event: get_object_or_404(
            EventShiftSignup, event=event, pk=signup_id, member=request.user))
        result = shift_workflow.transition(actor=request.user, event_id=pk, signup_id=signup_id,
            payload=self.input(request, CommandSerializer), action="withdraw")
        return Response(projections.signup(result.row))


class SignupCheckInView(SignupListView):
    http_method_names = ["post", "options"]
    action = "check_in"

    @extend_schema(summary="Check in for my shift",
                   request=CommandSerializer, responses={200: SignupSerializer, **ERRORS})
    def post(self, request, pk, makerspace_id, signup_id):
        self.event(request, pk, makerspace_id, standing=lambda event: get_object_or_404(
            EventShiftSignup, event=event, pk=signup_id, member=request.user))
        result = attendance_workflow.command(actor=request.user, event_id=pk, signup_id=signup_id,
            payload=self.input(request, CommandSerializer), action=self.action)
        return Response(projections.signup(result.row))


@extend_schema_view(post=extend_schema(summary="Check out of my shift"))
class SignupCheckOutView(SignupCheckInView):
    action = "check_out"
