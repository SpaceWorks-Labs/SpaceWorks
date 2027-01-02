"""Organizer status is separate from organizer/finance answer disclosure."""
from django.shortcuts import get_object_or_404
from django.db.models import F, Prefetch, Q
from drf_spectacular.utils import extend_schema, OpenApiParameter
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from apps.accounts import rbac
from apps.makerspaces.member_unit_scope import require_user_in_scope
from apps.events import event_authority, unit_scope
from apps.events.models import Event
from apps.payments.event_payouts.errors import require
from apps.payments.event_payouts.http import PayoutSessionMixin
from .http import PrivateView, authorized_body, paginated, staff_event
from . import serializers as s
from . import serializers_results as result
from .definition_models import EventStageForm
from .response_models import StageFormAssignment, StageFormResponse, StageFormResponseRevision
from .projections import detail
from . import console
from . import stage_workflow, assignment_workflow, milestone_workflow

KEY = [OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True)]


class StageDefinitionListView(PrivateView):
    @extend_schema(summary="List event stage forms", tags=["Event stage forms"], responses={200: result.DefinitionPage, **s.ERRORS})
    def get(self, request, pk):
        event = staff_event(request, pk, "edit_details")
        response = paginated(request, EventStageForm.objects.filter(event=event).order_by("pk"),
                             lambda row: s.StageDefinitionSerializer(row).data)
        response.data["allowed_actions"] = console.authoring_actions(request.user, event)
        return response

    @extend_schema(summary="Create an event stage form", tags=["Event stage forms"], parameters=KEY, request=s.StageConfigurationCommand,
                   responses={201: result.StageDefinitionResult, **s.ERRORS})
    def post(self, request, pk):
        return Response(stage_workflow.configure(event_id=pk, actor=request.user,
            data=authorized_body(request, pk, "edit_details", s.StageConfigurationCommand)), status=201)


class StageDefinitionDetailView(PrivateView):
    @extend_schema(summary="Get an event stage form", tags=["Event stage forms"], responses={200: s.StageDefinitionDetailSerializer, **s.ERRORS})
    def get(self, request, pk, stage_form_id):
        event = staff_event(request, pk, "edit_details")
        row = get_object_or_404(EventStageForm, event=event, pk=stage_form_id)
        return Response(s.StageDefinitionDetailSerializer(row, context={"actor": request.user}).data)

    @extend_schema(summary="Update an event stage form", tags=["Event stage forms"], parameters=KEY, request=s.StageConfigurationCommand,
                   responses={200: result.StageDefinitionResult, **s.ERRORS})
    def patch(self, request, pk, stage_form_id):
        return Response(stage_workflow.configure(event_id=pk, actor=request.user, stage_form_id=stage_form_id,
            data=authorized_body(request, pk, "edit_details", s.StageConfigurationCommand)))


class StageTransitionView(PrivateView):
    publish = True

    @extend_schema(summary="Publish or retire an event stage form", tags=["Event stage forms"], parameters=KEY,
                   request=s.StageCommand, responses={200: result.StageDefinitionResult, **s.ERRORS})
    def post(self, request, pk, stage_form_id):
        return Response(stage_workflow.transition(event_id=pk, actor=request.user, stage_form_id=stage_form_id,
            data=authorized_body(request, pk, "edit_details", s.StageCommand), publish=self.publish))


class StageAssignmentListView(PrivateView):
    @extend_schema(summary="List stage form assignments", tags=["Event stage forms"], responses={200: result.AssignmentPage, **s.ERRORS})
    def get(self, request, pk):
        actor = request.user
        # Resolved among the events this person can see or whose space's money they read, so another space's event
        # and a missing one get the same 404 (733), before the module and write checks could tell them apart.
        event = Event.objects.select_related("makerspace").filter(
            Q(pk__in=event_authority.visible_events(actor, Event.objects.all()).values("pk"))
            | Q(pk__in=rbac.scope_by_action(actor, rbac.Action.VIEW_FINANCE, Event.objects.all()).values("pk")),
            pk=pk).first()
        if event is None:
            raise NotFound()
        from apps.makerspaces.guards import require_module
        from apps.tenant_migration.gate_runtime import assert_write_allowed
        require_module(event.makerspace, "events")
        assert_write_allowed(event.makerspace_id)
        manager = event_authority.can(actor, event, "manage_registrations")
        finance = rbac.can(actor, rbac.Action.VIEW_FINANCE, event.makerspace_id)
        require(manager or finance, "permission_denied", status=403)
        organizer = manager and rbac.can(actor, rbac.Action.VIEW_AUDIT, event.makerspace_id)
        rows = unit_scope.narrow(StageFormAssignment.objects.filter(event=event), actor, event.makerspace_id,
                                 "owner_member_id")  # decision 2196: a unit-limited organiser lists their unit only
        submitted = Prefetch("response__submitted_revisions",
                             queryset=StageFormResponseRevision.objects.only("id", "response_id", "revision"))
        return paginated(request, rows.select_related(
            "stage_form", "response", "pinned_form_revision", "owner_member").prefetch_related(submitted).filter(
                Q(registration__isnull=False) | Q(application__submitted_at__isnull=False)).annotate(
                    submitted_revision_number=F("response__current_submitted_revision__revision")).order_by("pk"),
            console.assignment_projector(actor, event, manager=manager, organizer=organizer, finance=finance))


class StageActivateView(PrivateView):
    @extend_schema(summary="Activate an event stage form", tags=["Event stage forms"], parameters=KEY, request=s.StageActivationCommand,
                   responses={200: result.StageActivationPreview, 202: result.StageActivationResult, **s.ERRORS})
    def post(self, request, pk, stage_form_id):
        data = authorized_body(request, pk, "edit_details", s.StageActivationCommand)
        allowed = unit_scope.allowed_ids(request.user, Event.objects.only("makerspace_id").get(pk=pk).makerspace_id)
        if allowed is not None and not set(data["participant_ids"]) <= allowed:
            raise NotFound()
        return Response(stage_workflow.request_activation(event_id=pk, actor=request.user,
            stage_form_id=stage_form_id, data=data), status=200 if data["preview"] else 202)


class StageAssignmentCommandView(PrivateView):
    action = "cancel"
    serializer_class = s.CancelStageAssignmentCommand

    @extend_schema(summary="Cancel a stage form assignment", tags=["Event stage forms"], parameters=KEY, request=s.CancelStageAssignmentCommand,
                   responses={200: result.StageMutationResult, **s.ERRORS})
    def post(self, request, pk, assignment_id):
        return Response(assignment_workflow.manage(event_id=pk, actor=request.user, assignment_id=assignment_id,
            data=authorized_body(request, pk, "manage_registrations", self.serializer_class), action=self.action))


class StageShortlistView(PrivateView):
    @extend_schema(summary="Record a stage form shortlist", tags=["Event stage forms"], parameters=KEY, request=s.ShortlistCommand,
                   responses={200: result.StageShortlistResult, **s.ERRORS})
    def post(self, request, pk):
        data = authorized_body(request, pk, milestone_workflow.shortlist_permission(pk), s.ShortlistCommand)
        return Response(milestone_workflow.shortlist(event_id=pk, actor=request.user, data=data))


class StageReassignView(StageAssignmentCommandView):
    action, serializer_class = "reassign", s.ReassignStageAssignmentCommand

    @extend_schema(summary="Reassign a stage form", tags=["Event stage forms"], parameters=KEY, request=s.ReassignStageAssignmentCommand,
                   responses={200: result.StageMutationResult, **s.ERRORS})
    def post(self, request, pk, assignment_id):
        return super().post(request, pk, assignment_id)


class StageExtendView(StageAssignmentCommandView):
    action, serializer_class = "extend", s.ExtendStageAssignmentCommand

    @extend_schema(summary="Extend or reopen a stage form assignment", tags=["Event stage forms"], parameters=KEY, request=s.ExtendStageAssignmentCommand,
                   responses={200: result.StageMutationResult, **s.ERRORS})
    def post(self, request, pk, assignment_id):
        return super().post(request, pk, assignment_id)


class StageReopenView(StageExtendView):
    action = "reopen"


class StageResponseDetailView(PrivateView):
    @extend_schema(summary="Get a submitted stage form response", tags=["Event stage forms"], parameters=[OpenApiParameter("revision", int)],
                   responses={200: s.StageResponseDetailSerializer, **s.ERRORS})
    def get(self, request, pk, response_id):
        from apps.accounts.reauthentication import binding
        binding(request)
        event = staff_event(request, pk, "manage_registrations")
        response = get_object_or_404(StageFormResponse, pk=response_id, event=event)
        unit_scope.require(request.user, event.makerspace_id, response.owner_member_id)
        revision = request.query_params.get("revision")
        require(revision is None or revision.isdecimal() and len(revision) <= 10 and int(revision) > 0, "invalid_revision", status=400)
        projection = detail(actor=request.user, response=response, revision=int(revision) if revision else None)
        return Response(s.StageResponseDetailSerializer(projection).data)


class StageResponseFinanceDetailView(PayoutSessionMixin, PrivateView):
    @extend_schema(summary="Get a stage form response for finance", tags=["Event stage forms"], parameters=[OpenApiParameter("revision", int)],
                   responses={200: s.StageResponseFinanceDetailSerializer, **s.ERRORS})
    def get(self, request, pk, response_id):
        from apps.events.judging.prize_access import admit_finance_read
        from apps.makerspaces.guards import require_module
        response = get_object_or_404(StageFormResponse.objects.select_related("event__makerspace"), pk=response_id, event_id=pk)
        from apps.payments.event_payouts.authority import authorize
        from apps.tenant_migration.gate_runtime import assert_write_allowed
        authorize(request, response.event.makerspace)
        assert_write_allowed(response.event.makerspace_id)
        require_module(response.event.makerspace, "events")
        require_user_in_scope(request.user, response.event.makerspace_id, response.owner_member_id,
                              rbac.Action.VIEW_FINANCE)
        revision = request.query_params.get("revision")
        require(revision is None or revision.isdecimal() and len(revision) <= 10 and int(revision) > 0, "invalid_revision", status=400)
        admit_finance_read(response.event, request.user, lambda fresh: authorize(request, fresh.makerspace))
        projection = detail(actor=request.user, response=response, revision=int(revision) if revision else None, finance=True)
        return Response(s.StageResponseFinanceDetailSerializer(projection).data)
