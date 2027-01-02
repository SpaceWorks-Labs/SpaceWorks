from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework.response import Response
from apps.events import unit_scope
from .api_common import AdminView, paginated, page_schema
from .models_roles import EventRoleAssignment, EventRolePosting
from .models_shifts import EventShift, EventShiftSignup
from . import projections, management_workflow, role_queue, role_workflow, shift_workflow, attendance_workflow
from .serializers import (RoleSerializer, AdminPostingSerializer, ShiftSerializer, SignupSerializer, AdminShiftSerializer,
                          CommandSerializer, HoursAdjustSerializer, ERRORS)
from .serializers_management import (AdminRoleSerializer, PostingWriteSerializer, ShiftWriteSerializer,
                                     AdminAttendanceSerializer)


def require_person(request, event, model, pk):
    """A unit-limited organiser may not act on another unit's contributor (same 404 as a missing row)."""
    member_id = model.objects.filter(event_id=event.pk, pk=pk).values_list("member_id", flat=True).first()
    unit_scope.require(request.user, event.makerspace_id, member_id)


def require_mentor(request, event, payload, shift_id=None):
    """Newly chosen office-hours mentors come from the organiser's own unit; the one already set may stay."""
    chosen = payload.get("mentor_assignment_id")
    if chosen is None or shift_id and EventShift.objects.filter(
            event_id=event.pk, pk=shift_id, mentor_assignment_id=chosen).exists():
        return
    require_person(request, event, EventRoleAssignment, chosen)


class RolesView(AdminView):
    permission = "manage_team"
    feature = None

    @extend_schema(summary="List event contributor roles",
                   parameters=role_queue.PARAMETERS, responses={200: role_queue.page_schema(RoleSerializer), **ERRORS})
    def get(self, request, pk):
        event = self.event(request, pk)
        rows = EventRoleAssignment.objects.filter(event_id=pk).select_related("member").order_by("pk")
        rows, counts = role_queue.filtered(request, unit_scope.narrow(rows, request.user, event.makerspace_id, "member_id"))
        response = paginated(request, rows, role_queue.staff_role)
        response.data["state_counts"] = counts
        return response

    @extend_schema(summary="Create an event contributor role",
                   request=AdminRoleSerializer, responses={201: RoleSerializer, **ERRORS})
    def post(self, request, pk):
        event = self.event(request, pk)
        payload = self.input(request, AdminRoleSerializer)
        if payload.get("member_id") is not None:
            unit_scope.require(request.user, event.makerspace_id, payload["member_id"])
        result = management_workflow.save_role(actor=request.user, event_id=pk, payload=payload)
        return Response(projections.role(result.row), status=result.status)


class RoleDetailView(RolesView):
    http_method_names = ["get", "patch", "head", "options"]
    @extend_schema(summary="Read a contributor role", responses={200: RoleSerializer, **ERRORS})
    def get(self, request, pk, assignment_id):
        event = self.event(request, pk)
        from apps.events import event_authority
        row = get_object_or_404(EventRoleAssignment, pk=assignment_id, event_id=pk)
        unit_scope.require(request.user, event.makerspace_id, row.member_id)
        return Response(projections.role(row, detail=event_authority.can(request.user, event, None),
            actor=request.user))

    @extend_schema(summary="Update a contributor role",
                   request=AdminRoleSerializer, responses={200: RoleSerializer, **ERRORS})
    def patch(self, request, pk, assignment_id):
        require_person(request, self.event(request, pk), EventRoleAssignment, assignment_id)
        result = management_workflow.save_role(actor=request.user, event_id=pk, assignment_id=assignment_id,
            payload=self.input(request, AdminRoleSerializer))
        return Response(projections.role(result.row))


class RoleApproveView(RolesView):
    http_method_names = ["post", "options"]
    action = "approve"

    @extend_schema(summary="Approve a contributor role",
                   request=CommandSerializer, responses={200: RoleSerializer, **ERRORS})
    def post(self, request, pk, assignment_id):
        require_person(request, self.event(request, pk), EventRoleAssignment, assignment_id)
        result = role_workflow.transition(actor=request.user, event_id=pk, assignment_id=assignment_id,
            payload=self.input(request, CommandSerializer), action=self.action)
        return Response(projections.role(result.row))


@extend_schema_view(post=extend_schema(summary="Revoke a contributor role"))
class RoleRevokeView(RoleApproveView):
    action = "revoke"


class PostingsView(AdminView):
    permission = "view"
    feature = None

    @extend_schema(summary="List contributor postings",
                   responses={200: page_schema("AdminEventPostingPage", AdminPostingSerializer), **ERRORS})
    def get(self, request, pk):
        event = self.event(request, pk)
        from apps.events import event_authority
        roles = []
        if event_authority.can(request.user, event, "manage_volunteers"):
            roles.append("volunteer")
        if event_authority.can(request.user, event, "manage_team"):
            roles.append("mentor")
        return paginated(request, EventRolePosting.objects.filter(event_id=pk, role__in=roles).order_by("pk"), projections.admin_posting)

    @extend_schema(summary="Create a contributor posting",
                   request=PostingWriteSerializer, responses={201: AdminPostingSerializer, **ERRORS})
    def post(self, request, pk):
        self.event(request, pk)
        result = management_workflow.save_posting(actor=request.user, event_id=pk,
            payload=self.input(request, PostingWriteSerializer))
        return Response(projections.admin_posting(result.row), status=result.status)


class PostingDetailView(PostingsView):
    http_method_names = ["get", "patch", "head", "options"]

    @extend_schema(summary="Read a contributor posting", responses={200: AdminPostingSerializer, **ERRORS})
    def get(self, request, pk, posting_id):
        event = self.event(request, pk)
        row = get_object_or_404(EventRolePosting, pk=posting_id, event_id=pk)
        from apps.events import event_authority
        event_authority.require(request.user, event, "manage_team" if row.role == "mentor" else "manage_volunteers")
        return Response(projections.admin_posting(row))

    @extend_schema(summary="Update a contributor posting",
                   request=PostingWriteSerializer, responses={200: AdminPostingSerializer, **ERRORS})
    def patch(self, request, pk, posting_id):
        self.event(request, pk)
        result = management_workflow.save_posting(actor=request.user, event_id=pk, posting_id=posting_id,
            payload=self.input(request, PostingWriteSerializer))
        return Response(projections.admin_posting(result.row))


class ShiftsView(AdminView):
    permission = "view"
    feature = None

    @extend_schema(summary="List event shifts",
                   responses={200: page_schema("AdminEventShiftPage", ShiftSerializer), **ERRORS})
    def get(self, request, pk):
        event = self.event(request, pk)
        from apps.events import event_authority
        kinds = []
        if event_authority.can(request.user, event, "manage_volunteers"):
            kinds.append("volunteer")
        if event_authority.can(request.user, event, "manage_team"):
            kinds.append("office_hours")
        return paginated(request, EventShift.objects.filter(event_id=pk, kind__in=kinds).select_related("event").order_by("starts_at", "pk"), projections.shift)

    @extend_schema(summary="Create an event shift",
                   request=ShiftWriteSerializer, responses={201: ShiftSerializer, **ERRORS})
    def post(self, request, pk):
        event = self.event(request, pk)
        payload = self.input(request, ShiftWriteSerializer)
        require_mentor(request, event, payload)
        result = management_workflow.save_shift(actor=request.user, event_id=pk, payload=payload)
        return Response(projections.shift(result.row), status=result.status)


class ShiftDetailView(ShiftsView):
    http_method_names = ["get", "patch", "head", "options"]

    @extend_schema(summary="Read an event shift and its signups", responses={200: AdminShiftSerializer, **ERRORS})
    def get(self, request, pk, shift_id):
        event = self.event(request, pk)
        row = get_object_or_404(EventShift, pk=shift_id, event_id=pk)
        from apps.events import event_authority
        event_authority.require(request.user, event, "manage_team" if row.kind == "office_hours" else "manage_volunteers")
        data = projections.admin_shift(row, request.user)
        allowed = unit_scope.allowed_ids(request.user, event.makerspace_id)
        if allowed is not None:
            data["signups"] = [item for item in data["signups"] if item["member_id"] in allowed]
        return Response(data)

    @extend_schema(summary="Update an event shift",
                   request=ShiftWriteSerializer, responses={200: ShiftSerializer, **ERRORS})
    def patch(self, request, pk, shift_id):
        event = self.event(request, pk)
        payload = self.input(request, ShiftWriteSerializer)
        require_mentor(request, event, payload, shift_id)
        result = management_workflow.save_shift(actor=request.user, event_id=pk, shift_id=shift_id, payload=payload)
        return Response(projections.shift(result.row))


class SignupApproveView(AdminView):
    http_method_names = ["post", "options"]
    permission = "manage_volunteers"
    feature = "events.volunteering"

    @extend_schema(summary="Approve a shift signup",
                   request=CommandSerializer, responses={200: SignupSerializer, **ERRORS})
    def post(self, request, pk, signup_id):
        require_person(request, self.event(request, pk), EventShiftSignup, signup_id)
        result = shift_workflow.transition(actor=request.user, event_id=pk, signup_id=signup_id,
            payload=self.input(request, CommandSerializer), action="approve")
        return Response(projections.signup(result.row, owner=False))


class SignupWithdrawView(SignupApproveView):
    @extend_schema(summary="Withdraw a shift signup",
                   request=CommandSerializer, responses={200: SignupSerializer, **ERRORS})
    def post(self, request, pk, signup_id):
        require_person(request, self.event(request, pk), EventShiftSignup, signup_id)
        result = shift_workflow.transition(actor=request.user, event_id=pk, signup_id=signup_id,
            payload=self.input(request, CommandSerializer), action="withdraw", staff=True)
        return Response(projections.signup(result.row, owner=False))


class SignupAttendanceView(SignupApproveView):
    action = "check_in"

    @extend_schema(summary="Check someone in for a shift",
                   request=AdminAttendanceSerializer, responses={200: SignupSerializer, **ERRORS})
    def post(self, request, pk, signup_id):
        require_person(request, self.event(request, pk), EventShiftSignup, signup_id)
        result = attendance_workflow.command(actor=request.user, event_id=pk, signup_id=signup_id,
            payload=self.input(request, AdminAttendanceSerializer), action=self.action, staff=True)
        return Response(projections.signup(result.row, owner=False))


@extend_schema_view(post=extend_schema(summary="Check someone out of a shift"))
class SignupCheckOutView(SignupAttendanceView):
    action = "check_out"


class SignupVerifyHoursView(SignupAttendanceView):
    action = "verify_hours"

    @extend_schema(summary="Verify contribution hours",
                   request=CommandSerializer, responses={200: SignupSerializer, **ERRORS})
    def post(self, request, pk, signup_id):
        require_person(request, self.event(request, pk), EventShiftSignup, signup_id)
        result = attendance_workflow.command(actor=request.user, event_id=pk, signup_id=signup_id,
            payload=self.input(request, CommandSerializer), action=self.action, staff=True)
        return Response(projections.signup(result.row, owner=False))


@extend_schema_view(post=extend_schema(summary="Record a shift no-show"))
class SignupNoShowView(SignupAttendanceView):
    action = "no_show"


class SignupAdjustHoursView(SignupAttendanceView):
    @extend_schema(summary="Adjust verified contribution hours",
                   request=HoursAdjustSerializer, responses={200: SignupSerializer, **ERRORS})
    def post(self, request, pk, signup_id):
        require_person(request, self.event(request, pk), EventShiftSignup, signup_id)
        result = attendance_workflow.command(actor=request.user, event_id=pk, signup_id=signup_id,
            payload=self.input(request, HoursAdjustSerializer), action="adjust_hours", staff=True)
        return Response(projections.signup(result.row, owner=False))
