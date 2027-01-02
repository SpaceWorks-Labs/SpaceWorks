"""Item and room maintenance schedules, runs, a Technician's due list, and room outages."""

from django.db.models import F
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.audit.command_retry import KEYED, mark_repeat, sent_key
from apps.makerspaces.folded_capabilities import require_capability
from apps.makerspaces.origin_scope_concealment import is_object_addressed, uniform_object_refusal
from apps.maintenance.serializers_cost import MaintenanceCostFields
from apps.payments.money_fields import MoneyField

from . import areas, authority, maintenance_subjects as svc
from .models_service import RoomOutage, SubjectMaintenanceLog, SubjectMaintenanceSchedule
from .views_common import ERRORS, manageable_or_covered_machines, require_any, space_for
from apps.makerspaces.constants import MACHINES_MAINTENANCE

TAGS = ["Repairs maintenance"]
ITEM_ROOM = {areas.INVENTORY: areas.MAINTENANCE[areas.INVENTORY], areas.ROOMS: areas.MAINTENANCE[areas.ROOMS]}


class SubjectScheduleSerializer(serializers.ModelSerializer):
    subject_id = serializers.SerializerMethodField()
    subject_label = serializers.SerializerMethodField()

    class Meta:
        model = SubjectMaintenanceSchedule
        fields = ["id", "subject_type", "subject_id", "subject_label", "description", "interval_days", "next_due",
                  "is_active", "created_at", "updated_at"]

    def get_subject_id(self, row) -> int:
        return row.product_id or row.asset_id or row.room_id

    def get_subject_label(self, row) -> str:
        subject = row.asset or row.product or row.room
        return getattr(subject, "name", "") or getattr(subject, "asset_tag", "") or str(subject)


class SubjectScheduleWriteSerializer(serializers.Serializer):
    subject_type = serializers.ChoiceField(choices=list(svc.FIELDS), required=False)
    subject_id = serializers.IntegerField(min_value=1, required=False)
    description = serializers.CharField(max_length=2000, required=False)
    interval_days = serializers.IntegerField(min_value=1, max_value=3650, required=False)
    next_due = serializers.DateField(required=False)
    is_active = serializers.BooleanField(required=False)


class MaintenanceRunSerializer(MaintenanceCostFields):
    summary = serializers.CharField(max_length=4000)
    parts_note = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    cost = MoneyField(max_digits=13, decimal_places=3, min_value=0, allow_null=True, required=False,
                                    default=None, help_text="What the run cost; above zero it reaches the ledger.")


class SubjectLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubjectMaintenanceLog
        fields = ["id", "schedule_id", "subject_type", "performed_at", "summary", "parts_note", "cost"]


class MachineDueSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    machine_id = serializers.IntegerField()
    machine_name = serializers.CharField()
    description = serializers.CharField()
    next_due = serializers.DateField()
    # persona-fx-machines F9: a usage schedule is judged by its meter, not its date.
    trigger = serializers.CharField()
    overdue = serializers.BooleanField()
    usage_hours = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)
    job_count = serializers.IntegerField(allow_null=True)
    meter_hours = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True,
                                           help_text="Use since the last completion; null for a date-only schedule.")
    meter_jobs = serializers.IntegerField(allow_null=True)
    blocks_use = serializers.BooleanField(help_text="Locks the machine out once due (persona-fx-machines F10).")


class MyMaintenanceSerializer(serializers.Serializer):
    machine_schedules = MachineDueSerializer(many=True)
    schedules = SubjectScheduleSerializer(many=True)


class RoomOutageSerializer(serializers.ModelSerializer):
    room_name = serializers.CharField(source="room.name", read_only=True)

    class Meta:
        model = RoomOutage
        fields = ["id", "room_id", "room_name", "mode", "reason", "expected_back_at", "started_at", "ended_at",
                  "issue_id"]


class SubjectScheduleListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Item and room maintenance schedules I manage or cover",
                   responses={200: SubjectScheduleSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        space = space_for(request.user, makerspace_id)
        require_any(space, ITEM_ROOM)
        return Response(SubjectScheduleSerializer(svc.visible_schedules(request.user, space), many=True).data)

    @extend_schema(tags=TAGS, summary="Add an item or room maintenance schedule",
                   request=SubjectScheduleWriteSerializer, responses={201: SubjectScheduleSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = space_for(request.user, makerspace_id)
        body = SubjectScheduleWriteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = dict(body.validated_data)
        missing = {"subject_type", "subject_id", "description", "interval_days", "next_due"} - set(data)
        if missing:
            raise serializers.ValidationError({name: gettext("This field is required.") for name in sorted(missing)})
        subject = get_object_or_404(areas.subject_model(data["subject_type"]).objects.filter(makerspace=space),
                                    pk=data["subject_id"])
        row = svc.create_schedule(request.user, space, subject_type=data["subject_type"], subject=subject,
                                  description=data["description"], interval_days=data["interval_days"],
                                  next_due=data["next_due"])
        return Response(SubjectScheduleSerializer(row).data, status=status.HTTP_201_CREATED)


def _schedule(actor, pk):
    return get_object_or_404(rbac.scope_by_makerspace(actor, SubjectMaintenanceSchedule.objects.select_related(
        "makerspace", "product", "asset", "room")), pk=pk)


class SubjectScheduleDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Change or pause an item or room schedule",
                   request=SubjectScheduleWriteSerializer, responses={200: SubjectScheduleSerializer, **ERRORS})
    def patch(self, request, pk):
        schedule = _schedule(request.user, pk)
        svc._require_switch(schedule.makerspace, schedule.subject_type)
        if not areas.manager_may(request.user, schedule.makerspace_id, schedule.subject_type):
            raise PermissionDenied()
        body = SubjectScheduleWriteSerializer(data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        data = {key: value for key, value in body.validated_data.items()
                if key in ("description", "interval_days", "next_due", "is_active")}
        return Response(SubjectScheduleSerializer(svc.update_schedule(request.user, schedule, **data)).data)


class SubjectScheduleRunView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Log a maintenance run (the next due date moves on)", parameters=KEYED,
                   request=MaintenanceRunSerializer, responses={201: SubjectLogSerializer, **ERRORS})
    def post(self, request, pk):
        schedule = _schedule(request.user, pk)
        svc.require_run_authority(request.user, schedule)  # authorize before validating (593/733)
        body = MaintenanceRunSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        log = svc.run(request.user, schedule, **body.validated_data, idempotency_key=sent_key(request))
        return mark_repeat(Response(SubjectLogSerializer(log).data, status=status.HTTP_201_CREATED), log)


def _require_schedule_authority(actor, machine):
    """Decision 230 (d): a schedule outside the actor's machine types does not exist for them (404, not 403)."""
    from apps.machines import access
    if access.can_manage_machine(actor, machine) or authority.technician_on_machine(actor, machine):
        return
    if access.operator_level(actor, machine) is not None:
        raise PermissionDenied()
    if not rbac.can(actor, rbac.Action.RUN_MAINTENANCE, machine.makerspace_id):
        # Staff standing without machine or maintenance authority: 403 after the machines switch (593(1), 744);
        # a manager or technician whose links/coverage exclude this machine keeps the 404 (230(d)).
        from apps.admin_api.machine_access import refuse_without_machine_authority
        refuse_without_machine_authority(actor, machine)
    raise Http404


class MachineScheduleRunView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Complete a machine maintenance schedule (manager or covering Technician)",
                   parameters=KEYED,
                   request=MaintenanceRunSerializer, responses={201: SubjectLogSerializer, **ERRORS})
    def post(self, request, pk):
        from apps.maintenance.models import MaintenanceSchedule
        schedule = get_object_or_404(rbac.scope_by_makerspace(
            request.user, MaintenanceSchedule.objects.select_related("machine__makerspace"),
            makerspace_field="machine__makerspace_id"), pk=pk)
        require_capability(schedule.machine.makerspace, MACHINES_MAINTENANCE)
        try:
            _require_schedule_authority(request.user, schedule.machine)
        except Http404:
            grant = getattr(request, "device_grant", None)
            if getattr(grant, "authority", None) == "staff" and is_object_addressed(request):
                raise uniform_object_refusal() from None
            raise Http404(
                "No MaintenanceSchedule matches the given query."  # i18n-ignore: byte-identical to Django's untranslated get_object_or_404 detail (concealment)
            ) from None
        body = MaintenanceRunSerializer(data=request.data)  # authorize before validating (593/733)
        body.is_valid(raise_exception=True)
        log = svc.run_machine_schedule(request.user, schedule, **body.validated_data, idempotency_key=sent_key(request))
        return mark_repeat(Response({"id": log.pk, "schedule_id": schedule.pk, "subject_type": "machine",
                         "performed_at": log.performed_at, "summary": log.summary, "parts_note": log.parts_note,
                         "cost": log.cost},
                        status=status.HTTP_201_CREATED), log)


def _machine_due(row, today, meters_on, calendar_due):
    metered = meters_on and row.trigger != "days"
    meter_due = metered and ((row.usage_hours is not None and row.meter_hours >= row.usage_hours)
                             or (row.job_count is not None and row.meter_jobs >= row.job_count))
    return {"id": row.pk, "machine_id": row.machine_id, "machine_name": row.machine.name,
            "description": row.description, "next_due": row.next_due, "trigger": row.trigger,
            "overdue": bool(calendar_due(row, today) or meter_due), "usage_hours": row.usage_hours,
            "job_count": row.job_count, "meter_hours": row.meter_hours if metered else None,
            "meter_jobs": row.meter_jobs if metered else None, "blocks_use": row.blocks_use}


class MyMaintenanceView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Maintenance due in my coverage (machines, items, rooms)",
                   responses={200: MyMaintenanceSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        from apps.maintenance.models import MaintenanceSchedule
        space = space_for(request.user, makerspace_id)
        require_any(space, areas.MAINTENANCE)
        machine_rows = []
        if areas.on(space, areas.MAINTENANCE[areas.MACHINES]):
            machines = manageable_or_covered_machines(request.user, space, rbac.Action.RUN_MAINTENANCE)
            from apps.maintenance.meters import calendar_due, with_meter_readings
            from apps.makerspaces.platform import feature_enabled
            from apps.makerspaces.local_time import local_now
            today, meters_on = local_now(space).date(), feature_enabled(space, "maintenance.meters")
            schedules = with_meter_readings(MaintenanceSchedule.objects.filter(
                machine__in=machines, is_active=True)).select_related("machine").order_by("next_due", "id")[:500]
            machine_rows = [_machine_due(row, today, meters_on, calendar_due) for row in schedules]
        return Response({"machine_schedules": machine_rows, "schedules": SubjectScheduleSerializer(
            svc.visible_schedules(request.user, space), many=True).data})


class RoomOutageListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Room outages (open first)", responses={200: RoomOutageSerializer(many=True),
                                                                             **ERRORS})
    def get(self, request, makerspace_id):
        space = space_for(request.user, makerspace_id)
        if not (areas.on(space, areas.REPAIRS[areas.ROOMS]) or areas.on(space, areas.MAINTENANCE[areas.ROOMS])):
            areas.refuse(areas.REPAIRS[areas.ROOMS])
        rows = RoomOutage.objects.filter(makerspace=space).select_related("room")
        if not areas.manager_may(request.user, space.pk, "bookable_space"):
            if not rbac.can(request.user, rbac.Action.SET_SERVICE_STATE, space.pk):
                raise PermissionDenied()
            contact = authority.contact_for(request.user, space.pk)
            room_ids = [row.room_id for row in contact.coverage.all() if row.kind == "room"] if contact else []
            rows = rows.filter(room_id__in=room_ids)
        rows = rows.order_by(F("ended_at").asc(nulls_first=True), "-started_at", "-pk")
        return Response(RoomOutageSerializer(rows[:200], many=True).data)
