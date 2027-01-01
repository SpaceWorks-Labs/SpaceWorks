from collections.abc import Mapping

from django.utils.translation import gettext
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.lock_order import lock_makerspace, lock_makerspaces
from apps.accounts import rbac
from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.audit import services as audit
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.operations import report_schedule_holders as holders
from apps.operations.models_report_schedules import ReportSchedule
from apps.operations.report_delivery_retention import delete_schedule
from apps.operations.report_registry import REPORT_DEFINITIONS, REPORT_REGISTRY
from apps.operations.report_schedule_reach import manageable, manager_reaches
from apps.operations.report_schedule_services import run_schedule
from apps.operations.serializers_report_schedules import (
    ReportDeliverySerializer,
    ReportScheduleSerializer,
)
from apps.operations.serializers_reports import ReportErrorSerializer
from apps.operations.views_report_helpers import _makerspace_for_catalog
from apps.payments.payout_session import is_payout_report, require_full_session

ROOM_RULE = ("Staff limited to one unit receive 403 unit_scope_forbids for a room (`destination`) they newly choose; "
             "e-mail, role and action recipients stay open to them.")
ROOM_CHANGE_RULE = (" The same answer to every change of a schedule that has a room. Pausing it (`is_active: false`) and "
                    "taking the room out (`destination: null`) stay open.")
ERROR_RESPONSES = {
    400: OpenApiResponse(ReportErrorSerializer, description="Invalid schedule."),
    401: OpenApiResponse(ReportErrorSerializer, description="Authentication required."),
    403: OpenApiResponse(ReportErrorSerializer, description="Permission denied."),
    404: OpenApiResponse(ReportErrorSerializer, description="Makerspace or schedule not found, or the module is turned off."),
    423: OpenApiResponse(ReportErrorSerializer, description="Tenant writes are frozen."),
    503: OpenApiResponse(ReportErrorSerializer, description="Tenant write gate unavailable."),
}


def _require_room_change(user, schedule, changes):
    """What a room receives, and when, is decided for the whole space (sensitive-routes L4). `schedule`: the locked row."""
    stops = {"is_active": False, "destination": None}  # these two only take posts away
    if schedule.destination_id and any(name not in stops or value is not stops[name] for name, value in changes.items()):
        require_space_wide(user, schedule.makerspace_id, rbac.Action.MANAGE_MAKERSPACE)


def _refuse_payouts_on_a_device(request, *report_keys):
    """224(c)/226g: a device or token gets one answer for a payout report, before it learns a role, switch or module."""
    for key in report_keys:
        definition = REPORT_REGISTRY.get(str(key))
        if definition is not None and is_payout_report(definition):
            require_full_session(request)


def _asked_report(request):
    return request.data.get("report_key") if isinstance(request.data, Mapping) else None


def _scoped_schedule(user, pk, *, payouts_for=None, asked=None):
    """Resolve a schedule through the RBAC scope of ITS report's action (404 otherwise). ``payouts_for``: the request
    that changes or runs it. Deleting one shows no payout money, so a device may. ``asked``: the report a change asks for."""
    visible = ReportSchedule.objects.none()
    for action in {definition.required_action for definition in REPORT_DEFINITIONS}:
        visible = visible | rbac.scope_by_action(user, action, ReportSchedule.objects.all())
    # Built with the creator's reach: only the creator or the Space Manager manages it.
    report_key = manageable(user, visible).filter(pk=pk).values_list("report_key", flat=True).first()
    if report_key is None:
        raise Http404
    definition = REPORT_REGISTRY.get(report_key)
    if definition is not None and definition.platform_only:
        raise Http404
    action = definition.required_action if definition else rbac.Action.MANAGE_MAKERSPACE
    queryset = rbac.scope_by_action(
        user, action, ReportSchedule.objects.select_related("makerspace", "destination", "created_by")
    )
    schedule = get_object_or_404(queryset, pk=pk)
    if not manager_reaches(user, schedule, definition):
        raise Http404  # decision 2228: a file wider than the reader's own reach is not theirs to manage
    if payouts_for is not None:
        _refuse_payouts_on_a_device(payouts_for, report_key, asked)
    require_module(schedule.makerspace, "reports")
    return schedule


@extend_schema_view(
    get=extend_schema(
        tags=["Reports"], summary="List report schedules", request=None,
        responses={200: ReportScheduleSerializer(many=True), **ERROR_RESPONSES},
    ),
    post=extend_schema(
        tags=["Reports"], summary="Create report schedule", request=ReportScheduleSerializer,
        description=ROOM_RULE,
        responses={201: ReportScheduleSerializer, **ERROR_RESPONSES},
    ),
)
class ReportScheduleListCreateView(RecentReauthenticationMixin, generics.ListCreateAPIView):
    permission_classes = [IsActiveStaff]
    serializer_class = ReportScheduleSerializer

    def _makerspace(self):
        if not hasattr(self, "_resolved_makerspace"):
            makerspace = _makerspace_for_catalog(
                self.request.user, self.kwargs["makerspace_id"], before=lambda sid: require_module(sid, "reports"),
            )
            require_module(makerspace, "reports")
            self._resolved_makerspace = makerspace
        return self._resolved_makerspace

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "makerspace": self._makerspace()}

    def get_queryset(self):
        makerspace = self._makerspace()
        # Only schedules for reports this actor may run: a MANAGE_MAKERSPACE-only report's
        # schedule is invisible to a VIEW_AUDIT holder, exactly like the catalog. A
        # schedule whose report source is off is hidden too (kept, skipped by the runner).
        from .report_sources import definition_live
        keys = [
            definition.key for definition in REPORT_DEFINITIONS
            if not definition.platform_only
            and rbac.can(self.request.user, definition.required_action, makerspace.id)
            and definition_live(makerspace, definition)
        ]
        rows = ReportSchedule.objects.none()
        for action in {REPORT_REGISTRY[key].required_action for key in keys}:
            rows = rows | rbac.scope_by_action(self.request.user, action, ReportSchedule.objects.all())
        schedules = manageable(self.request.user, rows).filter(makerspace=makerspace, report_key__in=keys)
        wider = [row.pk for row in schedules.select_related("created_by")
                 if not manager_reaches(self.request.user, row, REPORT_REGISTRY[row.report_key])]
        return (
            schedules.exclude(pk__in=wider)
            .select_related("destination", "created_by")
            .order_by("-created_at", "-id")
        )

    def create(self, request, *args, **kwargs):
        _refuse_payouts_on_a_device(request, _asked_report(request))
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        makerspace = self._makerspace()
        definition = REPORT_REGISTRY[serializer.validated_data["report_key"]]
        require_action(self.request.user, definition.required_action, makerspace.id)
        holders.require_holder(self.request.user, makerspace.id, definition)  # decision 2337
        from apps.managed_hosting.extra_quotas import check_extra_quota_locked
        with transaction.atomic():
            # The quota check locks the same row again, so the first lock is already the strong one.
            lock_makerspace(makerspace.pk, role="write")
            check_extra_quota_locked(makerspace, "scheduled_reports")  # decision 328a: refuses only a NEW schedule
            schedule = serializer.save(makerspace=makerspace, created_by=self.request.user)
            audit.record(
                self.request.user, "report_schedule.created", makerspace=makerspace, target=schedule,
                meta={"schedule_id": schedule.pk, "report_key": schedule.report_key},
            )


class ReportScheduleDetailView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = ReportScheduleSerializer

    @extend_schema(
        tags=["Reports"], summary="Update report schedule", request=ReportScheduleSerializer,
        description=ROOM_RULE + ROOM_CHANGE_RULE,
        responses={200: ReportScheduleSerializer, **ERROR_RESPONSES},
    )
    def patch(self, request, pk, *args, **kwargs):
        asked = _asked_report(request)
        makerspace_id = _scoped_schedule(request.user, pk, payouts_for=request, asked=asked).makerspace_id
        with transaction.atomic():
            # Everything is decided on the locked row: a room or a report changed by somebody else since the first read
            # counts as it is now, so an old room id cannot put back a room that was taken out.
            lock_makerspaces((makerspace_id,), role="write")
            get_object_or_404(ReportSchedule.objects.select_for_update(), pk=pk)
            schedule = _scoped_schedule(request.user, pk, payouts_for=request, asked=asked)
            context = {"request": request, "makerspace": schedule.makerspace}
            serializer = ReportScheduleSerializer(schedule, data=request.data, partial=True, context=context)
            serializer.is_valid(raise_exception=True)
            _require_room_change(request.user, schedule, serializer.validated_data)
            new_key = serializer.validated_data.get("report_key", schedule.report_key)
            require_action(request.user, REPORT_REGISTRY[new_key].required_action, schedule.makerspace_id)
            if serializer.validated_data != {"is_active": False}:  # pausing is always open
                holders.require_holder(request.user, schedule.makerspace_id, REPORT_REGISTRY[new_key])
            schedule = serializer.save()
            audit.record(
                request.user, "report_schedule.updated", makerspace=schedule.makerspace, target=schedule,
                meta={"schedule_id": schedule.pk, "report_key": schedule.report_key},
            )
        return Response(ReportScheduleSerializer(schedule, context=context).data)

    @extend_schema(
        tags=["Reports"], summary="Delete report schedule", request=None,
        description="Removes the schedule and queues its files for private storage cleanup.",
        responses={204: None, **ERROR_RESPONSES},
    )
    def delete(self, request, pk, *args, **kwargs):
        schedule = _scoped_schedule(request.user, pk)
        delete_schedule(request.user, schedule)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReportScheduleRunNowView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = ReportDeliverySerializer

    @extend_schema(
        tags=["Reports"], summary="Run a report schedule now", request=None,
        description="Staff limited to one unit receive 403 unit_scope_forbids for a schedule that posts to a room.",
        responses={
            200: ReportDeliverySerializer,
            409: OpenApiResponse(ReportErrorSerializer, description="Schedule inactive or skipped."),
            **ERROR_RESPONSES,
        },
    )
    def post(self, request, pk, *args, **kwargs):
        schedule = _scoped_schedule(request.user, pk, payouts_for=request)
        definition = REPORT_REGISTRY.get(schedule.report_key)
        if definition is None:
            raise ValidationError({"report_key": [gettext("Report is unavailable on this deployment.")]})
        require_action(request.user, definition.required_action, schedule.makerspace_id)
        holders.require_holder(request.user, schedule.makerspace_id, definition)
        if schedule.destination_id:  # the runner itself never asks: a planned run keeps posting
            require_space_wide(request.user, schedule.makerspace_id, rbac.Action.MANAGE_MAKERSPACE)
        from apps.makerspaces.guards import require_feature
        from .report_sources import require_source
        if definition.required_feature:
            require_feature(schedule.makerspace, definition.required_feature)
        for source in definition.required_modules:
            require_source(schedule.makerspace, source)
        delivery = run_schedule(schedule.pk, force=True, actor=request.user, checked_report=schedule.report_key)
        if delivery is None:
            return Response(
                {"detail": gettext("Schedule is inactive or was skipped."), "code": "report_schedule_skipped"},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(ReportDeliverySerializer(delivery, context={"request": request}).data)


class ReportScheduleTakeOverView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = ReportScheduleSerializer

    @extend_schema(
        tags=["Reports"], summary="Take over a report schedule", request=holders.ReportScheduleTakeOverSerializer,
        description=("A space manager becomes the schedule's owner, so later runs use their reach (decision 2337). "
                     "Only the recipients and room named in the request stay."),
        responses={200: ReportScheduleSerializer, **ERROR_RESPONSES},
    )
    def post(self, request, pk, *args, **kwargs):
        makerspace_id = _scoped_schedule(request.user, pk, payouts_for=request).makerspace_id
        with transaction.atomic():  # decided on the locked row, like a change
            lock_makerspaces((makerspace_id,), role="write")
            get_object_or_404(ReportSchedule.objects.select_for_update(), pk=pk)
            schedule = _scoped_schedule(request.user, pk, payouts_for=request)
            definition = REPORT_REGISTRY.get(schedule.report_key)
            if definition is None:
                raise ValidationError({"report_key": [gettext("Report is unavailable on this deployment.")]})
            require_action(request.user, rbac.Action.MANAGE_MAKERSPACE, schedule.makerspace_id)
            require_space_wide(request.user, schedule.makerspace_id, rbac.Action.MANAGE_MAKERSPACE)
            require_action(request.user, definition.required_action, schedule.makerspace_id)
            holders.require_holder(request.user, schedule.makerspace_id, definition)
            confirmed = holders.ReportScheduleTakeOverSerializer(data=request.data)
            confirmed.is_valid(raise_exception=True)
            holders.take_over(schedule, request.user, confirmed.validated_data)
        schedule.refresh_from_db()
        context = {"request": request, "makerspace": schedule.makerspace}
        return Response(ReportScheduleSerializer(schedule, context=context).data)
